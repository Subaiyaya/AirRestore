"""4-minute timing: tile the AAC test decode to 240 s, render twice (AI+cache, then cache only)."""
import json, os, sys, time
import numpy as np, soundfile as sf
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from airrestore import audio_io, pipeline
from airrestore.infer import ApolloRunner
cfg = pipeline.load_config("lew" if pipeline.SOURCE else "apollo")
x, sr = audio_io.decode(os.path.join(ROOT, "tests", "ref_aac128.m4a"))
src = os.path.join(ROOT, "tests", "out", "long4min.wav")
sf.write(src, np.tile(x, (1, 8)).T, sr, subtype="FLOAT")
pipeline.clear_cache(src)
r = ApolloRunner(pipeline.ensure_model(cfg), cfg["model"], "auto")
p = dict(pipeline.DEFAULTS)
s1 = pipeline.render_file(src, os.path.join(ROOT, "tests", "out", "long4min_out1.wav"), p, lambda: r, cfg)
s2 = pipeline.render_file(src, os.path.join(ROOT, "tests", "out", "long4min_out2.wav"), p, lambda: r, cfg)
R = {k: {kk: s[kk] for kk in ("duration_s", "cached", "ai_seconds", "mix_seconds", "total_seconds", "realtime_x", "gpu_peak_mb")} for k, s in (("first", s1), ("second", s2))}
json.dump(R, open(os.path.join(ROOT, "tests", "out", "long4min.json"), "w"), indent=1, default=float)
print(json.dumps(R, indent=1, default=float))
