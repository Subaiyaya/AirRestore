"""Acceptance 5 at default settings: OLA (10 s / 2 s) vs one-shot on a 26 s segment (CPU, both).
Writes tests/out/ola_check.json."""
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from airrestore import audio_io, detect, pipeline, post  # noqa: E402
from airrestore.infer import ApolloRunner, MODEL_SR  # noqa: E402

cfg = pipeline.load_config("lew" if pipeline.SOURCE else "apollo")
dry, sr = audio_io.decode(os.path.join(ROOT, "tests", "ref_aac128.m4a"))
seg = dry[:, 2 * sr:28 * sr]
x44 = pipeline.to_model_sr(seg, sr)
cpu = ApolloRunner(pipeline.ensure_model(cfg), cfg["model"], "cpu")
t0 = time.time()
y_ola, info = cpu.process(x44, 10.0, 2.0)
y_one, _ = cpu.process(x44, 120.0, 2.0)
np.save(os.path.join(ROOT, "tests", "out", "ola_y_ola.npy"), y_ola); np.save(os.path.join(ROOT, "tests", "out", "ola_y_one.npy"), y_one)
fc, _ = pipeline.resolve_crossover(pipeline.DEFAULTS, detect.detect_cutoff(dry, sr), sr)
taps = post.highpass_taps(fc, MODEL_SR)
h_ola = post.zero_phase_fir(y_ola - x44, taps)
h_one = post.zero_phase_fir(y_one - x44, taps)
e = h_ola - h_one
near = np.zeros(x44.shape[1], bool)
for b in info["boundaries"]:
    near[max(0, b - 1024):b + int(info["overlap_s"] * MODEL_SR) + 1024] = True
dh = np.max(np.abs(np.diff(h_ola, axis=1)), axis=0)
R = {"segment_s": 26, "chunk_s": info["chunk_s"], "overlap_s": info["overlap_s"], "boundaries": info["boundaries"],
     "hf_residual_diff_db": round(10 * np.log10(np.sum(e ** 2) / np.sum(h_one ** 2)), 1),
     "max_abs_diff_near_boundaries_dbfs": round(20 * np.log10(np.max(np.abs(e[:, near])) + 1e-30), 1),
     "max_abs_diff_elsewhere_dbfs": round(20 * np.log10(np.max(np.abs(e[:, ~near])) + 1e-30), 1),
     "residual_jump_near": float(dh[near[1:]].max()), "residual_jump_elsewhere": float(dh[~near[1:]].max()),
     "cpu_seconds": round(time.time() - t0, 1)}
with open(os.path.join(ROOT, "tests", "out", "ola_check.json"), "w", encoding="utf-8") as f:
    json.dump(R, f, indent=1, default=float)
print(json.dumps(R, indent=1, default=float))
