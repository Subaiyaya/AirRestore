"""Acceptance 12/13: real Colab batch (2 files, ONE runtime) -> local cache -> local mix.
Writes tests/out/colab_e2e.json. Uses a separate cache dir (tests/out/colab_cache)."""
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from airrestore import colab_backend, pipeline  # noqa: E402

OUT = os.path.join(ROOT, "tests", "out")
pipeline.CACHE_DIR = os.path.join(OUT, "colab_cache")
shutil.rmtree(pipeline.CACHE_DIR, ignore_errors=True)
FILES = [os.path.join(ROOT, "tests", "ref_aac128.m4a"), os.path.join(ROOT, "tests", "ref_opus128.opus")]


def main():
    cfg = pipeline.load_config()
    log = {"auth_before": colab_backend.auth_status(), "stages": []}
    t0 = time.time()
    last = {}

    def prog(stage, frac, jid=None, detail=""):
        if last.get("stage") != stage:
            log["stages"].append({"stage": stage, "t": round(time.time() - t0, 1), "job": jid})
            last["stage"] = stage

    try:
        res = pipeline.colab_fill_cache(FILES, cfg, prog, None, chunk_s=20.0, overlap_s=2.0)
        log["colab_wall_s"] = round(time.time() - t0, 1)
        log["results"] = {os.path.basename(k): {"ok": v["ok"], "error": v["error"],
                                                "meta": {kk: v["meta"].get(kk) for kk in
                                                         ("gpu_name", "chunk_s", "overlap_s", "ai_seconds",
                                                          "delay_samples", "gpu_peak_mb", "colab", "backend")}
                                                if v.get("meta") else None}
                          for k, v in res.items()}
        log["mix"] = {}
        for p in FILES:
            o = os.path.join(OUT, "colab_" + os.path.splitext(os.path.basename(p))[0] + ".wav")
            st = pipeline.render_file(p, o, dict(pipeline.DEFAULTS, format="wav32f"), None, cfg)
            log["mix"][os.path.basename(p)] = {k: st[k] for k in ("cached", "backend", "mix_seconds",
                                                                  "total_seconds", "output_samples",
                                                                  "input_samples", "delay_samples")}
    finally:
        log["auth_after"] = colab_backend.auth_status()
        with open(os.path.join(OUT, "colab_e2e.json"), "w", encoding="utf-8") as f:
            json.dump(log, f, ensure_ascii=False, indent=1, default=str)
    print(json.dumps(log, ensure_ascii=False, indent=1, default=str)[:4000])


if __name__ == "__main__":
    main()
