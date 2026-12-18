# Adapted from fakerybakery/overtone at 61fa5b7 under Apache-2.0.
# AirRestore changes: package imports, local weights, progress and cancellation.
# See OVERTONE_LICENSE.txt and NOTICE.md.
"""High-level inference API, audio I/O, and overlap-add chunking."""

from __future__ import annotations

import json
from pathlib import Path


import numpy as np

import torch

from safetensors.torch import load_file

from .ot_models import BaseConfig, OvertoneFlowModel, SmallConfig
from .ot_spectral import HOP_LENGTH, SAMPLE_RATE

DEFAULT_REPO = "mrfakename/overtone"

VARIANTS = {
    "base": ("overtone-base.safetensors", "overtone-base.json"),
    "small": ("overtone-small.safetensors", "overtone-small.json"),
}


def resolve_device(device: str | torch.device = "auto") -> torch.device:
    if isinstance(device, torch.device):
        return device
    if device == "auto":
        if torch.cuda.is_available():
            return torch.device("cuda")
        if torch.backends.mps.is_available():
            return torch.device("mps")
        return torch.device("cpu")
    return torch.device(device)


def resolve_dtype(device: torch.device, fp16: bool = False) -> torch.dtype:
    if not fp16:
        return torch.float32
    if device.type == "cuda":
        return torch.bfloat16
    if device.type == "mps":
        return torch.float16
    return torch.float32


class Overtone:
    """Stereo 48 kHz bandwidth extension and codec restoration model."""

    def __init__(
        self,
        model: OvertoneFlowModel,
        device: torch.device,
        dtype: torch.dtype,
    ) -> None:
        self.model = model.eval()
        self.device = device
        self.dtype = dtype

    @classmethod
    def from_local(
        cls,
        weights_path: str | Path,
        config_path: str | Path,
        device: str | torch.device = "auto",
        fp16: bool = False,
    ) -> "Overtone":
        dev = resolve_device(device)
        dt = resolve_dtype(dev, fp16=fp16)

        with open(config_path, "r", encoding="utf-8") as f:
            cfg_dict = json.load(f)

        arch = cfg_dict.get("arch", "base")
        cfg = BaseConfig.from_dict(cfg_dict) if arch == "base" else SmallConfig.from_dict(cfg_dict)
        model = OvertoneFlowModel(cfg)

        state = load_file(str(weights_path), device="cpu")
        model.net.load_state_dict({k: v.float() for k, v in state.items()})
        model.to(device=dev)
        model.net.to(dtype=dt)
        return cls(model=model, device=dev, dtype=dt)

    @torch.inference_mode()
    def enhance(
        self,
        wav: np.ndarray,
        steps: int = 2,
        solver: str = "euler",
        chunk_seconds: float = 2.72,
        overlap: float = 0.25,
        seed: int = 42,
        callback=None,
    ) -> np.ndarray:
        """Enhance stereo [2, N] 48 kHz float32 audio with Hann overlap-add chunking."""
        if wav.ndim == 1:
            wav = np.stack([wav, wav], axis=0)
        if wav.shape[0] != 2:
            raise ValueError(f"Expected [2, N] stereo array, got shape {wav.shape}")

        wav = np.ascontiguousarray(wav, dtype=np.float32)
        N = wav.shape[1]
        chunk_frames = max(64, int(round(chunk_seconds * SAMPLE_RATE / HOP_LENGTH)))
        chunk_len = (chunk_frames - 1) * HOP_LENGTH
        hop = max(HOP_LENGTH * 8, int(chunk_len * (1.0 - overlap)))
        use_amp = self.device.type in ("cuda", "mps") and self.dtype != torch.float32

        if N <= chunk_len:
            x = torch.from_numpy(wav).unsqueeze(0).to(self.device)
            with torch.amp.autocast(self.device.type, dtype=self.dtype, enabled=use_amp):
                y = self.model.enhance_wav(x, steps=steps, solver=solver, seed=seed)
            return y[0].float().cpu().numpy()

        out = np.zeros((2, N), dtype=np.float64)
        w_sum = np.zeros((1, N), dtype=np.float64)
        fade = int(chunk_len - hop)
        win = np.ones(chunk_len, dtype=np.float64)
        if fade > 0:
            ramp = 0.5 * (1.0 - np.cos(np.linspace(0.0, np.pi, fade)))
            win[:fade] = ramp
            win[-fade:] = ramp[::-1]

        pos = 0
        chunk_idx = 0
        while pos < N:
            if callback:
                callback(pos / N)
            end = min(N, pos + chunk_len)
            seg = wav[:, pos:end]
            orig_l = seg.shape[1]
            if orig_l < chunk_len:
                seg = np.pad(seg, ((0, 0), (0, chunk_len - orig_l)), mode="reflect")

            x = torch.from_numpy(seg).unsqueeze(0).to(self.device)
            with torch.amp.autocast(self.device.type, dtype=self.dtype, enabled=use_amp):
                y = self.model.enhance_wav(x, steps=steps, solver=solver, seed=seed + chunk_idx)
            y_np = y[0].float().cpu().numpy()[:, :orig_l]

            w_seg = win[:orig_l].copy()
            if pos == 0:
                w_seg[:fade] = 1.0
            if end == N:
                w_seg[-min(fade, orig_l) :] = 1.0

            out[:, pos:end] += y_np * w_seg[None, :]
            w_sum[:, pos:end] += w_seg[None, :]
            if end == N:
                break
            pos += hop
            chunk_idx += 1

        return (out / np.maximum(w_sum, 1e-8)).astype(np.float32)

