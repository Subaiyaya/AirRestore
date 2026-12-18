"""Colab backend smoke test: one batch over tests/colab_in/*.flac on a Colab GPU.

  .venv\\Scripts\\python.exe tests\\colab_smoke.py [--prepare] [--cancel-at STAGE] [--chunk 20]

--prepare        convert tests/ref_aac128.m4a + tests/ref_opus128.opus -> tests/colab_in/*.flac (44.1k/24-bit)
--cancel-at S    call cancel() as soon as stage S (start/upload/infer/download) is reported (layer-3 test)
Writes results to tests/out/colab/<id>/ and tests/out/colab/run_log.json (or run_log_cancel.json).
"""
import argparse
import glob
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from airrestore import colab_backend as cb  # noqa: E402

IN_DIR = os.path.join(ROOT, "tests", "colab_in")
OUT_DIR = os.path.join(ROOT, "tests", "out", "colab")


def prepare():
    import soundfile as sf
    os.makedirs(IN_DIR, exist_ok=True)
    for src, name in (("ref_aac128.m4a", "aac128"), ("ref_opus128.opus", "opus128")):
        wav = os.path.join(IN_DIR, f".{name}.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", os.path.join(ROOT, "tests", src), "-ar", "44100",
                        "-c:a", "pcm_f32le", wav], check=True)
        x, sr = sf.read(wav, dtype="float32", always_2d=True)
        sf.write(os.path.join(IN_DIR, f"{name}.flac"), x, sr, format="FLAC", subtype="PCM_24")
        os.remove(wav)
        print("prepared", name, x.shape, sr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--cancel-at", default=None)
    ap.add_argument("--chunk", type=float, default=20.0)
    ap.add_argument("--overlap", type=float, default=2.0)
    a = ap.parse_args()
    if a.prepare:
        prepare()
    files = sorted(glob.glob(os.path.join(IN_DIR, "*.flac")))
    if not files:
        print("no tests/colab_in/*.flac (use --prepare); skipping")
        return 0
    from airrestore import pipeline
    model_path = pipeline.ensure_model(pipeline.load_config())

    st = cb.auth_status()
    print("auth:", st)
    if not st["ok"]:
        return 1

    jobs = [{"id": os.path.splitext(os.path.basename(p))[0], "input_flac44": p} for p in files]
    first, last, events = {}, {}, []
    t0 = time.time()
    flag = {"cancel": False}

    def progress(stage, frac, job_id, detail):
        now = round(time.time() - t0, 2)
        first.setdefault(stage, now)
        last[stage] = now
        events.append([now, stage, frac, job_id, detail])
        print(f"[{now:7.1f}s] {stage:8s} {frac if frac is not None else '':<7} {job_id or ''} {detail}", flush=True)
        if a.cancel_at and stage == a.cancel_at:
            flag["cancel"] = True

    log = {"jobs": jobs, "chunk_s": a.chunk, "overlap_s": a.overlap, "cancel_at": a.cancel_at}
    try:
        res = cb.run_batch(jobs, model_path, progress=progress, cancel=lambda: flag["cancel"],
                           chunk_s=a.chunk, overlap_s=a.overlap, out_dir=OUT_DIR, log=print)
        log["results"] = res
        log["outcome"] = "ok" if all(r["ok"] for r in res) else "partial"
    except Exception as exc:
        log["outcome"] = f"{type(exc).__name__}: {exc}"
        print("run_batch raised:", log["outcome"])
    log["wall_s"] = round(time.time() - t0, 2)
    log["stage_first_last_s"] = {k: [first[k], last[k]] for k in first}
    log["events_tail"] = events[-30:]
    # evidence that nothing is left running
    after = cb.auth_status()
    log["after_auth_status"] = after
    log["endpoint_file_exists"] = cb.ENDPOINT_FILE.is_file()
    print("after:", after, "endpoint file:", log["endpoint_file_exists"])
    os.makedirs(OUT_DIR, exist_ok=True)
    name = "run_log.json" if not a.cancel_at else f"run_log_cancel_{a.cancel_at}.json"
    with open(os.path.join(OUT_DIR, name), "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1, default=str)
    print("wrote", os.path.join(OUT_DIR, name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
