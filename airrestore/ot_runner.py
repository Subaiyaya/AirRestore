"""Overtone base: native stereo at 48 kHz, aligned to AirRestore's residual grid."""
import math
import time
from pathlib import Path

import numpy as np
from scipy.signal import firwin, resample_poly
import torch

from .ot_inference import Overtone
from .infer import Cancelled


def convert(x, old, new):
    if old == new:
        return x
    g = math.gcd(old, new)
    rate = max(old, new) // g
    window = firwin(240*rate+1, 1/rate, window=("kaiser", 14)).astype("f")
    return resample_poly(x, new//g, old//g, axis=-1, window=window).astype("f")


class OvertoneRunner:
    def __init__(self, path, device="auto"):
        self.device = ("cuda" if torch.cuda.is_available() else "cpu") if device == "auto" else device
        self.model = Overtone.from_local(path, Path(__file__).with_name("overtone-base.json"),
                                         device=self.device)
        self.load_info = {"engine": "Overtone base", "format": "safetensors"}

    def from_native(self, dry, sr, progress=None, cancel=None):
        started = time.perf_counter()

        def report(f):
            if cancel and cancel():
                raise Cancelled()
            if progress:
                progress(f, time.perf_counter()-started)

        x = convert(dry, sr, 48000)
        n = x.shape[-1]
        if n < 4096:
            x = np.pad(x, ((0, 0), (0, 4096-n)))
        if x.shape[0] == 1:
            x = np.repeat(x, 2, axis=0)
        y = self.model.enhance(x, steps=2, seed=42, callback=report)[:, :n]
        if dry.shape[0] == 1:
            y = y.mean(0, keepdims=True)
        y = convert(y, 48000, 44100)
        length = round(dry.shape[-1]*44100/sr)
        report(1)
        return y[:, :length], {"device": self.device, "chunk_s": 2.72, "overlap_s": .68}

    def process(self, x, chunk_s=10, overlap_s=2, progress=None, cancel=None):
        return self.from_native(x, 44100, progress, cancel)

