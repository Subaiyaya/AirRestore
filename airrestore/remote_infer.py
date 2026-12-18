"""AirRestore remote AI stage (runs on a Google Colab GPU runtime, launched detached).

Remote layout (WORK = /content/ar_work, created/uploaded by airrestore/colab_backend.py):
  WORK/ar_remote/__init__.py, apollo_model.py, infer.py   (exact copies of the local package files)
  WORK/remote_infer.py                                    (this file)
  WORK/model/<checkpoint>.ckpt                             (uploaded once per runtime)
  WORK/batch.json   {"ckpt": path, "chunk_s", "overlap_s", "jobs": [{"id", "input"}], "require_gpu": true}
  WORK/jobs/<id>/input.flac                                (44.1 kHz FLAC 24-bit)
  WORK/cancel                                              (presence = stop ASAP)
Outputs:
  WORK/out/<id>/model_out.flac   FLAC 24-bit 44.1 kHz of (delay-compensated model_out * store_gain)
  WORK/out/<id>/meta.json        {delay_samples, delay_corr, chunk_s, overlap_s, gpu_name, gpu_peak_mb,
                                  ai_seconds, store_gain, ...}
  WORK/status.json               stateless polling target (atomic writes)

The caller MUST divide the decoded model_out by meta["store_gain"].
Same code path as the local pipeline.ai_stage: ApolloRunner(...).process -> measure_delay -> shift.

Usage: python remote_infer.py <WORK> [--allow-cpu]   (--allow-cpu only for local offline tests)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

MODEL_CFG = {"sr": 44100, "win": 20, "feature_dim": 384, "layer": 6}


def _atomic_json(path: Path, data: dict) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _ensure_soundfile():
    try:
        import soundfile  # noqa: F401
    except ImportError:
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "soundfile"], check=True)
    import soundfile
    return soundfile


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    allow_cpu = "--allow-cpu" in argv
    argv = [a for a in argv if a != "--allow-cpu"]
    work = Path(argv[0] if argv else "/content/ar_work").resolve()
    status_path = work / "status.json"
    cancel_path = work / "cancel"
    batch = json.loads((work / "batch.json").read_text(encoding="utf-8"))
    jobs = list(batch["jobs"])
    n = max(1, len(jobs))
    status = {"state": "starting", "job_id": None, "job_index": 0, "n_jobs": len(jobs), "frac": 0.0,
              "overall": 0.0, "results": [], "error": None, "updated": time.time(), "pid": os.getpid()}

    def put(**kw):
        status.update(kw)
        status["updated"] = time.time()
        _atomic_json(status_path, status)

    put()
    try:
        sf = _ensure_soundfile()
        import numpy as np
        import torch

        sys.path.insert(0, str(work))
        from ar_remote.infer import ApolloRunner, Cancelled, measure_delay, shift

        require_gpu = bool(batch.get("require_gpu", True)) and not allow_cpu
        if require_gpu and not torch.cuda.is_available():
            raise RuntimeError("No CUDA GPU on this runtime (refusing CPU fallback) / 沒有 GPU，拒絕改用 CPU")
        gpu_name = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
        put(state="loading", gpu_name=gpu_name)
        t_load = time.time()
        if batch["ckpt"].endswith(".safetensors"):
            try:
                import safetensors
            except ImportError:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "safetensors"], check=True)
            from ar_remote.ot_runner import OvertoneRunner
            runner = OvertoneRunner(batch["ckpt"])
        else:
            runner = ApolloRunner(batch["ckpt"], dict(MODEL_CFG))
        load_s = round(time.time() - t_load, 3)
        put(state="running", load_seconds=load_s, load_info=runner.load_info)

        chunk_s = float(batch.get("chunk_s", 20.0))
        overlap_s = float(batch.get("overlap_s", 2.0))

        def cancel_cb():
            if cancel_path.exists():
                return True
            # ApolloRunner falls back to CPU on repeated OOM; on Colab that is forbidden -> abort.
            return require_gpu and runner.device != "cuda"

        for idx, job in enumerate(jobs):
            jid = str(job["id"])
            if cancel_path.exists():
                raise Cancelled()
            put(job_id=jid, job_index=idx, frac=0.0, overall=idx / n)
            res = {"id": jid, "ok": False, "error": None}
            try:
                x, sr = sf.read(str(work / job["input"]), dtype="float32", always_2d=True)
                if int(sr) != 44100:
                    raise ValueError(f"input must be 44.1 kHz, got {sr}")
                x = np.ascontiguousarray(x.T)
                t0 = time.time()
                last = [0.0]

                def prog(frac, _el, _idx=idx, _jid=jid):
                    now = time.time()
                    if frac >= 1.0 or now - last[0] >= 1.0:
                        last[0] = now
                        put(frac=float(frac), overall=(_idx + float(frac)) / n)

                y, info = runner.process(x, chunk_s, overlap_s, progress=prog, cancel=cancel_cb)
                if require_gpu and info.get("device") != "cuda":
                    raise RuntimeError("inference left the GPU (CPU fallback refused)")
                lag, corr = measure_delay(x, y)
                y = shift(y, lag).astype(np.float32)
                ai_s = round(time.time() - t0, 3)
                pk = float(np.max(np.abs(y))) if y.size else 0.0
                gain = 1.0 if pk < 0.99 else 0.99 / pk
                od = work / "out" / jid
                od.mkdir(parents=True, exist_ok=True)
                tmp = od / ".model_out.tmp.flac"
                sf.write(str(tmp), np.ascontiguousarray((y * gain).T), 44100, format="FLAC", subtype="PCM_24")
                os.replace(tmp, od / "model_out.flac")
                meta = {"delay_samples": int(lag), "delay_corr": round(float(corr), 4),
                        "chunk_s": info["chunk_s"], "overlap_s": info["overlap_s"],
                        "device": info["device"], "gpu_name": gpu_name,
                        "gpu_peak_mb": info.get("gpu_peak_mb"), "ai_seconds": ai_s,
                        "boundaries": info.get("boundaries", []), "store_gain": gain,
                        "store_gain_note": "model_out.flac = model_out * store_gain; divide by store_gain after decoding",
                        "load_seconds": load_s, "backend": "colab",
                        "torch": torch.__version__, "frames": int(x.shape[1]), "channels": int(x.shape[0])}
                _atomic_json(od / "meta.json", meta)
                res.update(ok=True, meta=meta, size=(od / "model_out.flac").stat().st_size)
            except Cancelled:
                raise
            except Exception as exc:  # per-job failure, continue with next job
                res["error"] = f"{type(exc).__name__}: {exc}"
                res["traceback"] = traceback.format_exc()[-2000:]
                if "CPU fallback" in str(exc) or "out of memory" in str(exc).lower():
                    status["results"].append(res)
                    raise
            status["results"].append(res)
            put(frac=1.0, overall=(idx + 1) / n)
        put(state="done", overall=1.0)
        return 0
    except BaseException as exc:
        name = type(exc).__name__
        if name == "Cancelled" and cancel_path.exists():
            put(state="cancelled", error="cancelled by user / 使用者取消")
        elif name == "Cancelled":
            put(state="error", error="GPU OOM forced a CPU fallback inside ApolloRunner; refused "
                                     "(lower chunk_s) / 顯存不足，拒絕改用 CPU")
        else:
            put(state="error", error=f"{name}: {exc}", traceback=traceback.format_exc()[-3000:])
        return 1


if __name__ == "__main__":
    sys.exit(main())
