"""Apollo loading and chunked overlap-add inference at 44.1 kHz."""
import time

import numpy as np
import torch

from .apollo_model import Apollo

MODEL_SR = 44100


class Cancelled(Exception):
    pass


OFFICIAL_SHA = "99d9af7f1ff20e63c393035513a655392818d66b4d7fc23d658175c1f15e8d76"


def _official_tensors(raw):
    """Only for the pinned HF archive. Drop training config before restricted loading."""
    from io import BytesIO
    from zipfile import ZipFile
    import pickletools

    buf = BytesIO()
    with ZipFile(BytesIO(raw)) as src, ZipFile(buf, "w") as out:
        for name in src.namelist():
            data = src.read(name)
            if name.endswith("/data.pkl"):
                # Close the protocol-2 dict after model_name and state_dict,
                # before model_args (OmegaConf) and infos.
                pos = next(i for op, arg, i in pickletools.genops(data)
                           if op.name == "BINUNICODE" and arg == "model_args")
                if pos != 97512:
                    raise ValueError("Unexpected Apollo checkpoint layout")
                data = data[:pos] + b"u."
            out.writestr(name, data)
    buf.seek(0)
    return torch.load(buf, map_location="cpu", weights_only=True)


def load_apollo(ckpt_path, sr=44100, win=20, feature_dim=384, layer=6):
    """Read official and local weights without unrestricted pickle."""
    import hashlib
    from pathlib import Path
    from torch.torch_version import TorchVersion

    info = {"weights_only": True, "allowlisted": []}
    raw = Path(ckpt_path).read_bytes()
    if hashlib.sha256(raw).hexdigest() == OFFICIAL_SHA:
        ck = _official_tensors(raw)
        feature_dim = 256
    else:
        from io import BytesIO
        with torch.serialization.safe_globals([TorchVersion]):
            ck = torch.load(BytesIO(raw), map_location="cpu", weights_only=True)
        info["allowlisted"] = ["torch.torch_version.TorchVersion"]
    del raw
    sd = ck.get("state_dict", ck) if isinstance(ck, dict) else ck
    if any(k.startswith("audio_model.") for k in sd):
        sd = {k[len("audio_model."):]: v for k, v in sd.items() if k.startswith("audio_model.")}
    model = Apollo(sr=sr, win=win, feature_dim=feature_dim, layer=layer)
    r = model.load_state_dict(sd, strict=True)
    info["missing"] = list(r.missing_keys)
    info["unexpected"] = list(r.unexpected_keys)
    info["n_keys"] = len(sd)
    model.eval()
    return model, info


RECEPTIVE_S = 0.6  # Apollo time receptive field: 6 layers x 3 convs x radius 3 frames x 10 ms = 0.54 s


def fade_weights(length, ov, margin=0):
    """Flat-top weight with Hann half-window ramps inside the ov-long overlap at both ends.
    The outer `margin` samples of each edge get weight 0, so samples whose model output is
    affected by the chunk edge (receptive field) never reach the result."""
    w = np.ones(length, np.float32)
    if ov > 0:
        m = int(min(margin, ov // 3))
        r = ov - 2 * m
        t = (np.arange(r) + 0.5) / r
        ramp = np.sin(0.5 * np.pi * t) ** 2  # Hann half window
        full = np.concatenate([np.zeros(m), ramp, np.ones(m)]).astype(np.float32)
        w[:ov] = full
        w[-ov:] = full[::-1]
    return w


class ApolloRunner:
    def __init__(self, ckpt_path, model_cfg=None, device="auto", fp16=False):
        cfg = model_cfg or {}
        self.model, self.load_info = load_apollo(ckpt_path, **cfg)
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device = device
        self.fp16 = bool(fp16) and device == "cuda"
        self.model.to(device)
        self.chunk_override = None  # learned after OOM

    def _run_chunk(self, x):
        """Channels are independent inside Apollo (B*nch); on GPU run them one at a time
        to halve peak memory. Result is identical to a joint forward."""
        outs = []
        groups = [x[c:c + 1] for c in range(x.shape[0])] if self.device == "cuda" else [x]
        with torch.inference_mode():
            for g in groups:
                t = torch.from_numpy(np.ascontiguousarray(g[None])).to(self.device)
                if self.fp16:
                    with torch.autocast("cuda", dtype=torch.float16):
                        y = self.model(t)
                else:
                    y = self.model(t)
                outs.append(y.float()[0].cpu().numpy())
        return np.concatenate(outs, 0)

    def auto_chunk_seconds(self, wanted_s, margin_mb=800.0):
        """Pick a chunk length that keeps peak VRAM below (free - margin) so Windows never
        spills into shared memory. Calibrated once by a 2 s single-channel probe."""
        if self.device != "cuda":
            return wanted_s
        if getattr(self, "_mb_per_s", None) is None:
            torch.cuda.empty_cache()
            base = torch.cuda.memory_allocated()
            torch.cuda.reset_peak_memory_stats()
            self._run_chunk(np.zeros((1, 2 * MODEL_SR), np.float32))
            self._mb_per_s = (torch.cuda.max_memory_allocated() - base) / 2 ** 20 / 2.0
            torch.cuda.empty_cache()
        torch.cuda.empty_cache()  # count our own cached blocks as free
        free_mb = torch.cuda.mem_get_info()[0] / 2 ** 20
        fit = (free_mb - margin_mb) / max(self._mb_per_s, 1.0)
        self.vram_info = {"free_mb": round(free_mb), "mb_per_s": round(self._mb_per_s, 1),
                          "fit_s": round(fit, 2)}
        return float(min(wanted_s, max(2.5, np.floor(fit * 2) / 2)))

    def _ola(self, x, chunk, ov, progress, cancel):
        ch, n = x.shape
        step = chunk - ov
        mode = "reflect" if n > ov else "constant"
        xp = np.pad(x, ((0, 0), (ov, ov)), mode=mode)
        L = xp.shape[1]
        nchunks = max(1, int(np.ceil((L - ov) / step)))
        out = np.zeros_like(x)
        norm = np.zeros(n, np.float32)
        w = fade_weights(chunk, ov, int(RECEPTIVE_S * MODEL_SR))
        t0 = time.time()
        for i in range(nchunks):
            if cancel and cancel():
                raise Cancelled()
            s = i * step
            # Only synthesize the last partial block up to its reflected
            # context. Keep its start fixed on the original analysis grid.
            part = xp[:, s:s + chunk]
            needed = max(882, 2 * ov)
            if part.shape[1] < needed:
                part = np.pad(part, ((0, 0), (0, needed - part.shape[1])))
            y = self._run_chunk(part)[:, :chunk]
            a, b = max(0, s - ov), min(n, s - ov + y.shape[1])
            sl = slice(a + ov - s, b + ov - s)
            out[:, a:b] += w[sl] * y[:, sl]
            norm[a:b] += w[sl]
            if progress:
                progress((i + 1) / nchunks, time.time() - t0)
        out /= np.maximum(norm, 1e-8)
        # chunk boundaries (start of each crossfade) in original-signal coordinates
        bounds = [i * step - ov for i in range(1, nchunks)]
        bounds = [b for b in bounds if 0 < b < n]
        return out, bounds

    def process(self, x, chunk_s=10.0, overlap_s=2.0, progress=None, cancel=None):
        """x: float32 [ch, n] at 44.1 kHz. Returns (y same shape, info)."""
        sr = MODEL_SR
        want = self.chunk_override or chunk_s
        if self.device == "cuda":
            want = self.auto_chunk_seconds(want)
        chunk = int(round(want * sr))
        ov = int(round(min(overlap_s, want / 3) * sr))
        if chunk >= x.shape[1] + 2 * ov:
            chunk = x.shape[1] + 2 * ov  # short input: one chunk
        info = {"device": self.device, "fp16": self.fp16}
        if self.device == "cuda":
            torch.cuda.reset_peak_memory_stats()
        while True:
            ov_eff = min(ov, chunk // 3)
            try:
                y, bounds = self._ola(x.astype(np.float32, copy=False), chunk, ov_eff, progress, cancel)
                break
            except torch.OutOfMemoryError:
                torch.cuda.empty_cache()
                if chunk > int(2.5 * sr):
                    chunk //= 2
                    self.chunk_override = chunk / sr
                    continue
                if self.device == "cuda":  # last resort: CPU
                    self.device = "cpu"
                    self.fp16 = False
                    self.model.to("cpu")
                    continue
                raise
        info.update(chunk_s=chunk / sr, overlap_s=ov_eff / sr, boundaries=bounds,
                    device=self.device, vram=getattr(self, "vram_info", None))
        if self.device == "cuda":
            info["gpu_peak_mb"] = round(torch.cuda.max_memory_allocated() / 2 ** 20, 1)
        return y, info


def measure_delay(x, y, sr=MODEL_SR, max_lag=2048, seg_s=20.0):
    """Lag (samples) of y relative to x using 1-8 kHz band cross-correlation.
    Positive = y is late. Returns (lag, peak_correlation)."""
    n = x.shape[1]
    seg = min(n, int(seg_s * sr))
    # pick the loudest segment
    if n > seg:
        hopn = seg // 2
        e = [np.sum(x[:, s:s + seg] ** 2) for s in range(0, n - seg + 1, hopn)]
        s0 = int(np.argmax(e)) * hopn
    else:
        s0 = 0
    a = x[:, s0:s0 + seg].mean(0).astype(np.float64)
    b = y[:, s0:s0 + seg].mean(0).astype(np.float64)
    nfft = 1 << int(np.ceil(np.log2(2 * seg)))
    A = np.fft.rfft(a, nfft)
    B = np.fft.rfft(b, nfft)
    f = np.fft.rfftfreq(nfft, 1 / sr)
    m = (f >= 1000) & (f <= 8000)
    A = A * m
    B = B * m
    cc = np.fft.irfft(B * np.conj(A), nfft)
    lags = np.concatenate([np.arange(0, max_lag + 1), np.arange(-max_lag, 0)])
    vals = np.concatenate([cc[:max_lag + 1], cc[-max_lag:]])
    k = int(np.argmax(vals))
    ea = 2 * np.sqrt(np.sum(np.abs(A) ** 2) * np.sum(np.abs(B) ** 2)) / nfft
    corr = float(vals[k] / ea) if ea > 0 else 0.0
    return int(lags[k]), corr


def shift(y, lag):
    """Shift y left by lag samples (positive lag = y late), zero-filled, same length."""
    if lag == 0:
        return y
    out = np.zeros_like(y)
    if lag > 0:
        out[:, :-lag] = y[:, lag:]
    else:
        out[:, -lag:] = y[:, :lag]
    return out
