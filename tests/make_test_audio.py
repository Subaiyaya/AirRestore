"""Generate a 30 s full-band synthetic reference (44.1 kHz stereo) and codec versions.

Content: chord partials (with many harmonics reaching 22 kHz), broadband noise bed with a
slow envelope, hi-hat / cymbal-like transients (high-passed noise bursts with metallic
partials). Then: ffmpeg AAC 128k (.m4a) and libopus 128k (.opus, decodes at 48 kHz).
"""
import os
import subprocess
import sys

import numpy as np
import soundfile as sf
from scipy.signal import butter, sosfilt

HERE = os.path.dirname(os.path.abspath(__file__))
SR = 44100
DUR = 30.0


def make(seed=1):
    rng = np.random.default_rng(seed)
    n = int(SR * DUR)
    t = np.arange(n) / SR
    out = np.zeros((2, n))
    # chords: 4 chords x 7.5 s, partials up to Nyquist with 1/k^0.7 roll-off
    chords = [[220.0, 277.18, 329.63], [196.0, 246.94, 293.66],
              [174.61, 220.0, 261.63], [207.65, 261.63, 311.13]]
    seg = n // 4
    for ci, ch in enumerate(chords):
        s, e = ci * seg, (ci + 1) * seg
        tt = t[s:e] - t[s]
        env = np.minimum(1, tt / 0.05) * np.exp(-tt / 6.0)
        for f0 in ch:
            k = 1
            while f0 * k < SR / 2 - 200:
                amp = 0.05 / k ** 0.7
                for c in range(2):
                    ph = rng.uniform(0, 2 * np.pi)
                    det = 1 + (c - 0.5) * 0.0007
                    out[c, s:e] += amp * env * np.sin(2 * np.pi * f0 * k * det * tt + ph)
                k += 1
    # broadband noise bed (pinkish, tilt -2 dB/oct), slow envelope
    for c in range(2):
        w = rng.standard_normal(n)
        W = np.fft.rfft(w)
        f = np.fft.rfftfreq(n, 1 / SR)
        W *= (np.maximum(f, 50) / 1000.0) ** (-0.33)
        nb = np.fft.irfft(W, n)
        nb /= np.std(nb)
        out[c] += 0.02 * nb * (0.6 + 0.4 * np.sin(2 * np.pi * 0.2 * t + c))
    # hi-hats (8th notes, 120 bpm) and a cymbal every 2 bars
    hp = butter(4, 6000, "highpass", fs=SR, output="sos")
    hat_len = int(0.12 * SR)
    for i, st in enumerate(np.arange(0, DUR - 0.2, 0.25)):
        s = int(st * SR)
        L = hat_len if i % 4 else int(0.25 * SR)
        tt = np.arange(L) / SR
        for c in range(2):
            b = sosfilt(hp, rng.standard_normal(L)) * np.exp(-tt / (0.03 if i % 4 else 0.08))
            metal = sum(np.sin(2 * np.pi * fm * tt) for fm in (7300, 9100, 11850, 14700, 17900, 20300))
            b += 0.15 * metal * np.exp(-tt / 0.04) * rng.uniform(0.7, 1.0)
            out[c, s:s + L] += (0.18 if i % 2 == 0 else 0.11) * b
    cyl = int(2.5 * SR)
    for st in np.arange(0, DUR - 3, 4.0):
        s = int(st * SR)
        tt = np.arange(cyl) / SR
        for c in range(2):
            b = sosfilt(hp, rng.standard_normal(cyl)) * np.exp(-tt / 0.8)
            out[c, s:s + cyl] += 0.12 * b
    out *= 0.89 / np.max(np.abs(out))  # -1 dBFS peak
    return out.astype(np.float32)


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit(r.stderr)


def main():
    ref = os.path.join(HERE, "ref_fullband.wav")
    x = make()
    sf.write(ref, x.T, SR, subtype="PCM_24")
    aac = os.path.join(HERE, "ref_aac128.m4a")
    opus = os.path.join(HERE, "ref_opus128.opus")
    run(["ffmpeg", "-v", "error", "-y", "-i", ref, "-c:a", "aac", "-b:a", "128k", aac])
    run(["ffmpeg", "-v", "error", "-y", "-i", ref, "-c:a", "libopus", "-b:a", "128k", opus])
    for p in (ref, aac, opus):
        print(p, os.path.getsize(p))


if __name__ == "__main__":
    main()
