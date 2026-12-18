"""AirRestore Colab backend: run the Apollo AI stage on a headless Google Colab GPU.

Two halves live in this one file:
  * local API (main .venv, Python 3.11): auth_status(), run_batch(), stop_all(), cleanup_stale()
  * bridge (envs/colab, Python 3.13 + google-colab-cli 0.8.0), started as a subprocess:
        envs/colab/Scripts/python.exe -I -X utf8 -u airrestore/colab_backend.py bridge <cmd> ...
    Module-level imports are stdlib only so the bridge env needs nothing but google-colab-cli.

Authentication: OAuth2 token shared via the
Windows Credential Manager (keyring service "google-colab-cli"), no drive.mount, Jupyter Contents API
uploads/downloads in 4 MB chunks (sha256-verified), remote job started detached + stateless polling of
status.json, accelerator L4 then T4, never CPU.

Shutdown layers (runtime is always released):
  1. bridge `finally`: runtime.stop + client.unassign (retried) on success / error / cancel / Ctrl+C /
     SIGTERM / parent-process death (watchdog thread interrupts the main thread).
  2. endpoint file envs/colab/ar_state/active_endpoint.json: written right after assignment, removed
     only after a confirmed unassign. cleanup_stale() (called at the start of every run_batch, and by
     run_batch's own finally if the bridge had to be killed) unassigns any orphan it records.
  3. stop button: cancel() -> flag file -> bridge drops a remote cancel flag (remote loop stops between
     chunks) and goes to layer 1. stop_all() unassigns every runtime of the account (emergency).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COLAB_PY = ROOT / "envs" / "colab" / "Scripts" / "python.exe"
STATE_DIR = ROOT / "envs" / "colab" / "ar_state"
ENDPOINT_FILE = STATE_DIR / "active_endpoint.json"
REMOTE_INFER = Path(__file__).with_name("remote_infer.py")
PKG_DIR = Path(__file__).resolve().parent

REMOTE_ROOT = "/content/ar_work"
REMOTE_REL = "content/ar_work"

SETUP_HINT = (
    r'setup: uv venv envs\colab --python 3.13 && '
    r'uv pip install --python envs\colab\Scripts\python.exe '
    r'google-colab-cli==0.8.0 ; one-time login: envs\colab\Scripts\colab.exe usage '
    r'(paste the code from the browser)'
)


# =====================================================================================
# shared helpers (stdlib only)
# =====================================================================================
def _atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def _sha256_file(path, chunk=1 << 20) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _pid_alive(pid) -> bool:
    """True if a process with this pid is running. Never signals the process."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.get_last_error() == 5  # access denied -> exists
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _safe_id(s: str) -> str:
    keep = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(s))
    return keep[:48] or "job"


# =====================================================================================
# LOCAL API (main .venv)
# =====================================================================================
def _bridge_cmd(*args) -> list:
    return [str(COLAB_PY), "-I", "-X", "utf8", "-u", str(Path(__file__).resolve()), "bridge", *map(str, args)]


def _run_bridge_simple(args, timeout=120.0) -> dict:
    r = subprocess.run(_bridge_cmd(*args), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", stdin=subprocess.DEVNULL, timeout=timeout)
    for ln in reversed((r.stdout or "").splitlines()):
        ln = ln.strip()
        if ln.startswith("{"):
            try:
                return json.loads(ln)
            except json.JSONDecodeError:
                continue
    raise RuntimeError(f"colab bridge {args[0]} failed (rc={r.returncode}): "
                       f"{(r.stderr or r.stdout or '').strip()[-800:]}")


def auth_status() -> dict:
    """{"ok": bool, "detail": str}. Checks env + stored OAuth token + one cheap API call
    (list runtimes / compute-unit balance). Never assigns a runtime."""
    if not COLAB_PY.is_file():
        return {"ok": False, "detail": f"Colab env missing ({COLAB_PY}) / 尚未建立 Colab 環境。{SETUP_HINT}"}
    try:
        res = _run_bridge_simple(["status"], timeout=90.0)
    except subprocess.TimeoutExpired:
        return {"ok": False, "detail": "Colab status check timed out (network?) / 檢查 Colab 登入逾時"}
    except Exception as exc:
        return {"ok": False, "detail": str(exc)}
    return {"ok": bool(res.get("ok")), "detail": str(res.get("detail", ""))}


def stop_all() -> dict:
    """Emergency: unassign every Colab runtime of this account. Returns {"released": [...]}"""
    res = _run_bridge_simple(["unassign", "--all"], timeout=120.0)
    ENDPOINT_FILE.unlink(missing_ok=True)
    return res


def cleanup_stale(log=None) -> list:
    """Release the runtime recorded in the endpoint file if its bridge process is gone."""
    info = _read_json(ENDPOINT_FILE)
    if not info:
        ENDPOINT_FILE.unlink(missing_ok=True)
        return []
    if _pid_alive(info.get("bridge_pid")):
        raise RuntimeError("Another Colab batch is still running (bridge pid "
                           f"{info.get('bridge_pid')}) / 另一個 Colab 批次仍在執行")
    ep = str(info.get("endpoint") or "")
    if not ep:
        ENDPOINT_FILE.unlink(missing_ok=True)
        return []
    res = _run_bridge_simple(["unassign", ep], timeout=120.0)
    ENDPOINT_FILE.unlink(missing_ok=True)
    if log:
        log(f"[colab] released orphan runtime {ep}")
    return list(res.get("released") or [])


def _validate_jobs(jobs) -> list:
    import soundfile as sf
    if not jobs:
        raise ValueError("run_batch: empty job list / 沒有工作")
    out, seen = [], set()
    for j in jobs:
        jid = str(j["id"])
        rid = _safe_id(jid)
        if rid in seen:
            raise ValueError(f"duplicate job id {jid!r}")
        seen.add(rid)
        p = Path(j["input_flac44"]).resolve()
        if not p.is_file():
            raise FileNotFoundError(f"input not found / 找不到輸入檔: {p}")
        info = sf.info(str(p))
        if int(info.samplerate) != 44100 or not (0 < info.frames < 10 ** 12):
            raise ValueError(f"{p.name}: must be a 44.1 kHz FLAC with a valid length "
                             f"(got {info.samplerate} Hz, {info.frames} frames)")
        out.append({"id": jid, "rid": rid, "input": str(p), "seconds": info.frames / 44100.0})
    return out


def run_batch(jobs, model_path, progress=None, cancel=None, chunk_s=20.0, overlap_s=2.0, *,
              out_dir=None, gpu_priority=("L4", "T4"), log=None) -> list:
    """Run Apollo on Colab for all jobs with ONE runtime (weights uploaded once).

    jobs: [{"id": str, "input_flac44": path}]  (44.1 kHz FLAC 24-bit, prepared by caller)
    progress(stage, frac, job_id, detail): stage in start/upload/infer/download/done
    cancel(): -> bool, polled every 0.5 s; True -> remote stop + runtime shutdown, then raises
              airrestore.infer.Cancelled.
    out_dir: where results go (default <input dir>/colab_out); per job <out_dir>/<id>/model_out.flac
             + meta.json.  IMPORTANT: decoded model_out.flac must be divided by meta["store_gain"].
    Returns [{"id", "ok", "model_out_flac", "meta", "error"}] in job order.
    Raises RuntimeError for batch-level failures (no auth, no GPU, network, remote crash).
    Never falls back to CPU or to the local GPU.
    """
    def _p(stage, frac, jid=None, detail=""):
        if progress:
            try:
                progress(stage, frac, jid, detail)
            except Exception:
                pass

    def _log(msg):
        if log:
            try:
                log(msg)
            except Exception:
                pass

    if not COLAB_PY.is_file():
        raise RuntimeError(f"Colab env missing / 尚未建立 Colab 環境 ({COLAB_PY}). {SETUP_HINT}")
    model_path = Path(model_path).resolve()
    if not model_path.is_file():
        raise FileNotFoundError(f"model checkpoint not found / 找不到模型: {model_path}")
    vjobs = _validate_jobs(jobs)
    if cancel and cancel():
        from .infer import Cancelled
        raise Cancelled()

    cleanup_stale(log=_log)  # layer 2: release an orphan from a crashed previous run

    batch_dir = STATE_DIR / f"batch_{time.strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:6]}"
    batch_dir.mkdir(parents=True, exist_ok=True)
    cancel_file = batch_dir / "cancel"
    total_audio_s = sum(j["seconds"] for j in vjobs)
    by_rid = {}
    for j in vjobs:
        od = Path(out_dir) if out_dir else Path(j["input"]).parent / "colab_out"
        j["out_dir"] = str((od / j["rid"]).resolve())
        by_rid[j["rid"]] = j
    spec = {
        "parent_pid": os.getpid(),
        "cancel_file": str(cancel_file),
        "endpoint_file": str(ENDPOINT_FILE),
        "gpu_priority": list(gpu_priority),
        "chunk_mb": 4,
        "upload_workers": 4,
        "download_workers": 3,
        "poll_s": 2.0,
        "run_timeout_s": 900.0 + 3.0 * total_audio_s,
        "model_path": str(model_path),
        "code_files": {
            **{f"ar_remote/{f}": str(PKG_DIR / f) for f in (
                "ot_inference.py", "ot_blocks.py", "ot_spectral.py", "ot_models.py",
                "ot_runner.py", "overtone-base.json", "OVERTONE_LICENSE.txt")},
            "ar_remote/apollo_model.py": str(PKG_DIR / "apollo_model.py"),
            "ar_remote/infer.py": str(PKG_DIR / "infer.py"),
            "remote_infer.py": str(REMOTE_INFER),
        },
        "chunk_s": float(chunk_s),
        "overlap_s": float(overlap_s),
        "jobs": [{"id": j["id"], "rid": j["rid"], "input": j["input"], "out_dir": j["out_dir"]} for j in vjobs],
    }
    spec_path = batch_dir / "spec.json"
    _atomic_write_json(spec_path, spec)

    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.Popen(_bridge_cmd("run", spec_path), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace", env=env)
    state = {"cancelled": False}

    def _watch_cancel():
        while proc.poll() is None:
            try:
                if cancel and cancel():
                    state["cancelled"] = True
                    cancel_file.write_text("cancel", encoding="utf-8")
                    _p("done", 0.0, None, "cancelling: stopping Colab runtime / 取消中，正在關閉 Colab")
                    return
            except Exception:
                pass
            time.sleep(0.5)

    threading.Thread(target=_watch_cancel, daemon=True).start()

    result_ev, error_ev, tail = None, None, []
    unassigned = None
    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.strip()
            if not line:
                continue
            ev = None
            if line.startswith("{"):
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    ev = None
            if not isinstance(ev, dict) or "ev" not in ev:
                tail.append(line)
                del tail[:-40]
                _log(line)
                continue
            kind = ev["ev"]
            if kind == "progress":
                _p(ev.get("stage"), ev.get("frac"), ev.get("job_id"), ev.get("detail", ""))
            elif kind == "log":
                tail.append(ev.get("text", ""))
                del tail[:-40]
                _log(ev.get("text", ""))
            elif kind == "result":
                result_ev = ev
            elif kind == "error":
                error_ev = ev
            elif kind == "unassigned":
                unassigned = ev
                _log(f"[colab] runtime released: {ev.get('endpoint')} ok={ev.get('ok')}")
        rc = proc.wait()
    finally:
        if proc.poll() is None:  # parent interrupted (exception / KeyboardInterrupt): layer 3 + 1
            try:
                cancel_file.write_text("cancel", encoding="utf-8")
            except Exception:
                pass
            try:
                proc.wait(timeout=90)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if ENDPOINT_FILE.is_file():  # bridge died without a confirmed unassign: layer 2 now
            try:
                cleanup_stale(log=_log)
            except Exception as exc:
                _log(f"[colab] WARNING: orphan cleanup failed: {exc}")

    if state["cancelled"]:
        from .infer import Cancelled
        raise Cancelled()
    if result_ev is None:
        msg = (error_ev or {}).get("error") or ("\n".join(tail[-12:]) or f"bridge exit code {rc}")
        raise RuntimeError(f"Colab batch failed / Colab 執行失敗: {msg}")
    if unassigned is not None and not unassigned.get("ok"):
        _log("[colab] WARNING: runtime unassign not confirmed; call colab_backend.stop_all()")

    batch_meta = {k: result_ev.get(k) for k in ("endpoint", "gpu_requested", "gpu_name", "timings",
                                                "cu_rate_hourly", "cu_balance_before")}
    out = []
    remote_by_rid = {r["rid"]: r for r in result_ev.get("results", [])}
    for j in vjobs:
        r = remote_by_rid.get(j["rid"]) or {"ok": False, "error": "no result from remote"}
        flac = Path(j["out_dir"]) / "model_out.flac"
        meta = dict(r.get("meta") or {})
        meta["colab"] = batch_meta
        ok = bool(r.get("ok")) and flac.is_file()
        out.append({"id": j["id"], "ok": ok, "model_out_flac": str(flac) if ok else None,
                    "meta": meta, "error": None if ok else (r.get("error") or "download missing")})
    _p("done", 1.0, None, f"{sum(o['ok'] for o in out)}/{len(out)} ok")
    try:
        import shutil
        shutil.rmtree(batch_dir, ignore_errors=True)
    except Exception:
        pass
    return out


# =====================================================================================
# BRIDGE (envs/colab, Python 3.13 + google-colab-cli 0.8.0)
# =====================================================================================
_EMIT_LOCK = threading.Lock()


class _Abort(Exception):
    pass


def _emit(**payload) -> None:
    line = json.dumps(payload, ensure_ascii=False, default=str)
    with _EMIT_LOCK:
        try:
            sys.stdout.write(line + "\n")
            sys.stdout.flush()
        except Exception:
            pass  # parent gone: keep going so finally can unassign


def _retry(fn, label, retries=3, delay=2.0):
    last = None
    for i in range(retries):
        try:
            return fn()
        except (_Abort, KeyboardInterrupt):
            raise
        except Exception as exc:
            last = exc
            if i + 1 < retries:
                _emit(ev="log", text=f"[bridge] {label} failed ({exc}); retry {i + 1}/{retries}")
                time.sleep(delay)
    raise last


def _factories():
    import types as _types
    from colab_cli.auth import _get_token_from_keyring, get_credentials
    from colab_cli.client import Accelerator, Client, Prod, Variant
    from colab_cli.contents import ContentsClient
    from colab_cli.runtime import ColabRuntime

    def logged_in():
        try:
            return bool(_get_token_from_keyring())
        except Exception:
            return False

    def client():
        return Client(Prod(), get_credentials())

    def assign(cl, gpu):
        return cl.assign(uuid.uuid4(), variant=Variant.GPU, accelerator=Accelerator[gpu.upper()])

    def runtime(url, token):
        return ColabRuntime(url, token)

    def contents(url, token):
        return ContentsClient(_types.SimpleNamespace(url=url, token=token))

    return logged_in, client, assign, runtime, contents


def _exec(runtime, code, timeout=300.0) -> str:
    outs = runtime.execute_code(code, timeout=timeout)
    texts, errs = [], []
    for o in outs or []:
        if "text" in o:
            texts.append(o["text"])
        elif o.get("output_type") == "error":
            errs.append(f"{o.get('ename')}: {o.get('evalue')}\n" + "".join(o.get("traceback") or []))
    if errs:
        raise RuntimeError(errs[-1][-2500:])
    return "".join(texts)


def _bridge_status() -> dict:
    logged_in, client_f, *_ = _factories()
    if not logged_in():
        return {"ok": False, "detail": "Not logged in to Google Colab (no OAuth token in Windows Credential "
                                       "Manager) / 尚未登入 Colab。" + SETUP_HINT}
    try:
        cl = client_f()
        n = len(cl.list_assignments())
        detail = f"logged in; active runtimes: {n}"
        try:
            u = cl.get_consumption_user_info()
            detail += f"; compute units: {u.paid_compute_units_balance:.2f}"
        except Exception:
            pass
        return {"ok": True, "detail": detail, "active_runtimes": n}
    except Exception as exc:
        return {"ok": False, "detail": f"Colab API check failed / Colab 驗證失敗: {type(exc).__name__}: {exc}"}


def _bridge_unassign(endpoint=None, all_vms=False) -> dict:
    _, client_f, *_ = _factories()
    cl = client_f()
    released = []
    targets = [a.endpoint for a in cl.list_assignments()] if all_vms else [endpoint]
    for ep in targets:
        if ep:
            cl.unassign(ep)
            released.append(ep)
    return {"released": released, "remaining": [a.endpoint for a in cl.list_assignments()]}


def _bridge_run(spec: dict) -> None:
    import _thread
    import signal

    # colab_cli retries a 503 "Service Unavailable" assign 3x with 10/20/40 s backoff (~3-4 min when L4
    # is sold out); one retry is enough before we move on to the next accelerator.
    os.environ.setdefault("COLAB_CLI_ASSIGN_RETRIES", str(int(spec.get("assign_retries", 1))))
    logged_in, client_f, assign_f, runtime_f, contents_f = _factories()
    if not logged_in():
        raise RuntimeError("Not logged in to Google Colab / 尚未登入 Colab。" + SETUP_HINT)

    cancel_file = Path(spec["cancel_file"])
    ep_file = Path(spec["endpoint_file"])
    parent_pid = int(spec.get("parent_pid") or 0)
    chunk_bytes = max(256 * 1024, int(spec.get("chunk_mb", 4)) * 1024 * 1024)
    up_workers = max(1, int(spec.get("upload_workers", 4)))
    dl_workers = max(1, int(spec.get("download_workers", 3)))
    poll_s = float(spec.get("poll_s", 2.0))
    run_timeout_s = float(spec.get("run_timeout_s", 1800.0))
    jobs = spec["jobs"]
    flags = {"parent_dead": False, "done": False}

    def check():
        if flags["parent_dead"]:
            raise _Abort("parent process died / 主程式已結束")
        if cancel_file.exists():
            raise _Abort("cancelled / 已取消")

    def watchdog():
        while not flags["done"]:
            if parent_pid and not _pid_alive(parent_pid):
                flags["parent_dead"] = True
                _thread.interrupt_main()
                return
            time.sleep(1.0)

    threading.Thread(target=watchdog, daemon=True).start()

    def on_signal(signum, _f):
        raise KeyboardInterrupt(f"signal {signum}")

    for s in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", None)):
        if s is not None:
            try:
                signal.signal(s, on_signal)
            except Exception:
                pass

    timings = {}
    t0 = time.monotonic()
    check()
    _emit(ev="progress", stage="start", frac=0.0, detail="requesting Colab GPU / 申請 Colab GPU")
    client = client_f()
    cu_before = None
    try:
        cu_before = client.get_consumption_user_info().paid_compute_units_balance
    except Exception:
        pass

    # Cycle L4 -> T4 -> L4 ... (503 "Service Unavailable" is common and transient) until assign_deadline_s.
    assigned, gpu_req, errs = None, "", []
    gpus = [str(x).upper() for x in spec.get("gpu_priority") or ["L4", "T4"]]
    deadline = time.monotonic() + float(spec.get("assign_deadline_s", 600.0))
    rnd = 0
    while assigned is None:
        rnd += 1
        for g in gpus:
            check()
            try:
                assigned = assign_f(client, g)
                gpu_req = g
                break
            except Exception as exc:
                msg = str(exc)
                errs.append(f"{g}#{rnd}: {msg[-160:]}")
                _emit(ev="log", text=f"[bridge] {g} unavailable (round {rnd}): {msg[-160:]}")
                if "412" in msg or "TooManyAssignments" in type(exc).__name__:
                    raise RuntimeError("Colab refused: too many active runtimes / 已有太多 Colab 執行階段 "
                                       "(run colab_backend.stop_all())") from exc
        if assigned is None:
            if time.monotonic() > deadline:
                break
            _emit(ev="progress", stage="start", frac=0.0, detail=f"GPU busy, retry round {rnd + 1} / GPU 忙碌重試")
            for _ in range(15):
                check()
                time.sleep(1.0)
    if assigned is None:
        raise RuntimeError("No Colab GPU available (CPU fallback refused) / 拿不到 Colab GPU（不降級 CPU）: "
                           + " | ".join(errs[-4:]))

    endpoint = assigned.endpoint
    proxy = {"url": assigned.runtime_proxy_info.url, "token": assigned.runtime_proxy_info.token}
    runtime = contents = None
    cu_rate = None
    gpu_name = gpu_req
    unassign_ok = False
    try:
        _atomic_write_json(ep_file, {"endpoint": endpoint, "gpu_requested": gpu_req, "bridge_pid": os.getpid(),
                                     "parent_pid": parent_pid, "assigned_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        _emit(ev="assigned", endpoint=endpoint, gpu_requested=gpu_req)
        runtime = runtime_f(proxy["url"], proxy["token"])
        contents = contents_f(proxy["url"], proxy["token"])
        try:
            cu_rate = client.get_consumption_user_info().consumption_rate_hourly
        except Exception:
            pass

        # ---- start: dirs + code
        rids = [j["rid"] for j in jobs]
        dirs = [f"{REMOTE_ROOT}/{d}" for d in ("ar_remote", "model", "jobs", "out", "dl")] + \
               [f"{REMOTE_ROOT}/jobs/{r}" for r in rids]
        _retry(lambda: _exec(runtime, "import pathlib,shutil\n"
                                      f"shutil.rmtree({REMOTE_ROOT!r} + '/out', ignore_errors=True)\n"
                                      f"for d in {dirs!r}: pathlib.Path(d).mkdir(parents=True, exist_ok=True)\n"
                                      f"pathlib.Path({REMOTE_ROOT!r} + '/ar_remote/__init__.py').write_text('')\n"
                                      "import torch\nprint(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU')\n",
                             timeout=180.0), "init remote dirs")
        for rel, local in spec["code_files"].items():
            check()
            _retry(lambda l=local, r=rel: contents.upload(l, f"{REMOTE_REL}/{r}"), f"upload {rel}")
        timings["start_s"] = round(time.monotonic() - t0, 2)
        _emit(ev="progress", stage="start", frac=1.0, detail=f"{gpu_req} assigned")

        # ---- upload: weights once per runtime, then inputs (chunked, parallel, sha-verified)
        t1 = time.monotonic()
        model_local = Path(spec["model_path"])
        model_remote = f"model/{model_local.name}"
        items = [(model_local, model_remote, "model")] + \
                [(Path(j["input"]), f"jobs/{j['rid']}/input.flac", j["id"]) for j in jobs]
        total = sum(p.stat().st_size for p, _, _ in items)
        done_b = [0]
        lock = threading.Lock()

        def on_bytes(n, jid):
            with lock:
                done_b[0] += n
                frac = done_b[0] / max(1, total)
            _emit(ev="progress", stage="upload", frac=round(frac, 4), job_id=None if jid == "model" else jid,
                  detail=f"{done_b[0] / 2**20:.1f}/{total / 2**20:.1f} MB")

        for local, rel, jid in items:
            _upload_chunked(contents_f, proxy, runtime, local, rel, chunk_bytes, up_workers,
                            lambda n, _j=jid: on_bytes(n, _j), check)
        timings["upload_s"] = round(time.monotonic() - t1, 2)
        timings["upload_mb"] = round(total / 2**20, 1)

        # ---- infer: detached background process + stateless polling
        t2 = time.monotonic()
        batch = {"ckpt": f"{REMOTE_ROOT}/{model_remote}", "chunk_s": spec["chunk_s"],
                 "overlap_s": spec["overlap_s"], "require_gpu": True,
                 "jobs": [{"id": j["rid"], "input": f"jobs/{j['rid']}/input.flac"} for j in jobs]}
        launch = (
            "import json, os, pathlib, subprocess, sys\n"
            f"wr = pathlib.Path({REMOTE_ROOT!r})\n"
            "for f in ('status.json', 'cancel', 'runner.log'):\n"
            "    (wr / f).unlink(missing_ok=True)\n"
            f"(wr / 'batch.json').write_text({json.dumps(json.dumps(batch))}, encoding='utf-8')\n"
            "env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONUTF8='1')\n"
            "log = open(wr / 'runner.log', 'w', encoding='utf-8')\n"
            "p = subprocess.Popen([sys.executable, '-u', str(wr / 'remote_infer.py'), str(wr)], stdout=log,\n"
            "                     stderr=subprocess.STDOUT, env=env, cwd=str(wr), start_new_session=True)\n"
            "print('AR_STARTED', p.pid)\n"
        )
        _retry(lambda: _exec(runtime, launch, timeout=120.0), "launch remote job")
        status = _poll(contents, client, endpoint, proxy, runtime_f, contents_f, jobs, poll_s,
                       run_timeout_s, check, t2)
        gpu_name = status.get("gpu_name") or gpu_name
        timings["infer_s"] = round(time.monotonic() - t2, 2)
        timings["model_load_s"] = status.get("load_seconds")

        # ---- download
        t3 = time.monotonic()
        results = []
        rid_map = {j["rid"]: j for j in jobs}
        ok_rids = [r["id"] for r in status.get("results", []) if r.get("ok")]
        for r in status.get("results", []):
            results.append({"rid": r["id"], "ok": bool(r.get("ok")), "error": r.get("error"),
                            "meta": r.get("meta")})
        if ok_rids:
            _download_outputs(contents_f, proxy, runtime, rid_map, ok_rids, chunk_bytes, dl_workers, check)
        for r in results:
            if r["ok"]:
                od = Path(rid_map[r["rid"]]["out_dir"])
                m = _read_json(od / "meta.json") or r.get("meta") or {}
                m["colab_gpu_requested"] = gpu_req
                _atomic_write_json(od / "meta.json", m)
                r["meta"] = m
        timings["download_s"] = round(time.monotonic() - t3, 2)
        timings["total_s"] = round(time.monotonic() - t0, 2)
        _emit(ev="result", results=results, endpoint=endpoint, gpu_requested=gpu_req, gpu_name=gpu_name,
              timings=timings, cu_rate_hourly=cu_rate, cu_balance_before=cu_before)
    finally:
        flags["done"] = True
        if contents is not None and (cancel_file.exists() or flags["parent_dead"]):
            try:  # tell the remote loop to stop (cheap; VM is released right after anyway)
                with tempfile.TemporaryDirectory() as td:
                    p = Path(td) / "cancel"
                    p.write_text("1")
                    contents.upload(str(p), f"{REMOTE_REL}/cancel")
            except Exception:
                pass
        try:
            if runtime is not None:
                runtime.stop(shutdown_kernel=True)
        except Exception:
            pass
        last_exc = None
        for delay in (2.0, 4.0, 6.0, 8.0, 0.0):
            try:
                client.unassign(endpoint)
                unassign_ok = True
                break
            except Exception as exc:
                last_exc = exc
                if delay:
                    time.sleep(delay)
        if unassign_ok:
            ep_file.unlink(missing_ok=True)
        _emit(ev="unassigned", endpoint=endpoint, ok=unassign_ok,
              error=None if unassign_ok else str(last_exc))


def _upload_chunked(contents_f, proxy, runtime, local: Path, rel: str, chunk_bytes, workers, on_bytes, check):
    from concurrent.futures import ThreadPoolExecutor, as_completed
    size = local.stat().st_size
    sha = _sha256_file(local)
    n_parts = max(1, (size + chunk_bytes - 1) // chunk_bytes)
    tls = threading.local()

    def cc():
        key = (proxy["url"], proxy["token"])
        e = getattr(tls, "e", None)
        if e is None or e[0] != key:
            e = (key, contents_f(*key))
            tls.e = e
        return e[1]

    with tempfile.TemporaryDirectory(prefix="ar_up_") as td:
        def one(i):
            check()
            with open(local, "rb") as f:
                f.seek(i * chunk_bytes)
                data = f.read(chunk_bytes)
            pl = Path(td) / f"p{i:05d}"
            pl.write_bytes(data)
            _retry(lambda: cc().upload(str(pl), f"{REMOTE_REL}/{rel}.part_{i:05d}"), f"upload {local.name} #{i}")
            pl.unlink(missing_ok=True)
            return len(data)

        with ThreadPoolExecutor(max_workers=min(workers, n_parts)) as pool:
            futs = [pool.submit(one, i) for i in range(n_parts)]
            try:
                for fu in as_completed(futs):
                    on_bytes(fu.result())
            except BaseException:
                for fu in futs:
                    fu.cancel()
                raise
    check()
    code = (
        "import hashlib, os, pathlib\n"
        f"dst = pathlib.Path({REMOTE_ROOT!r}) / {rel!r}\n"
        f"parts = [pathlib.Path(str(dst) + '.part_%05d' % i) for i in range({n_parts})]\n"
        "tmp = dst.with_name('.' + dst.name + '.tmp')\n"
        "h = hashlib.sha256(); total = 0\n"
        "with open(tmp, 'wb') as out:\n"
        "    for p in parts:\n"
        "        b = p.read_bytes(); out.write(b); h.update(b); total += len(b); p.unlink()\n"
        f"assert total == {size}, f'size mismatch {{total}} != {size}'\n"
        f"assert h.hexdigest() == {sha!r}, 'sha256 mismatch after upload'\n"
        "os.replace(tmp, dst)\nprint('ASSEMBLED')\n"
    )
    _retry(lambda: _exec(runtime, code, timeout=300.0), f"assemble {local.name}")


def _poll(contents, client, endpoint, proxy, runtime_f, contents_f, jobs, poll_s, run_timeout_s, check, t_start):
    rid_to_id = {j["rid"]: j["id"] for j in jobs}
    last_upd, last_seen_t = None, time.monotonic()
    t_refresh = time.monotonic()
    net_down = False
    with tempfile.TemporaryDirectory(prefix="ar_poll_") as td:
        st_local = Path(td) / "status.json"
        log_local = Path(td) / "runner.log"
        while True:
            check()
            now = time.monotonic()
            if now - t_start > run_timeout_s:
                raise TimeoutError(f"remote inference exceeded {int(run_timeout_s)} s / 雲端推論逾時")
            st = None
            try:
                try:
                    contents.download(f"{REMOTE_REL}/status.json", str(st_local))
                    st = _read_json(st_local)
                except FileNotFoundError:
                    st = None
                if net_down:
                    _emit(ev="log", text="[bridge] network back")
                    net_down = False
                if now - t_refresh > 60.0:
                    t_refresh = now
                    match = next((a for a in client.list_assignments() if a.endpoint == endpoint), None)
                    if match is None:
                        raise RuntimeError("Colab runtime disappeared / Colab 執行階段已消失")
                    rp = match.runtime_proxy_info
                    if (rp.url, rp.token) != (proxy["url"], proxy["token"]):
                        proxy.update(url=rp.url, token=rp.token)
                        contents = contents_f(rp.url, rp.token)
            except (RuntimeError, _Abort, KeyboardInterrupt):
                raise
            except Exception as exc:
                if not net_down:
                    _emit(ev="log", text=f"[bridge] network hiccup, retrying ({exc})")
                    net_down = True
            if st:
                if st.get("updated") != last_upd:
                    last_upd, last_seen_t = st.get("updated"), now
                state = st.get("state")
                jid = rid_to_id.get(st.get("job_id"), st.get("job_id"))
                _emit(ev="progress", stage="infer", frac=round(float(st.get("overall") or 0.0), 4), job_id=jid,
                      detail=f"{st.get('gpu_name', '')} job {int(st.get('job_index', 0)) + 1}/{st.get('n_jobs')} "
                             f"{float(st.get('frac') or 0) * 100:.0f}%")
                if state == "done":
                    return st
                if state in ("error", "cancelled"):
                    tail = ""
                    try:
                        contents.download(f"{REMOTE_REL}/runner.log", str(log_local))
                        tail = log_local.read_text(encoding="utf-8", errors="replace")[-1500:]
                    except Exception:
                        pass
                    raise RuntimeError(f"remote {state}: {st.get('error')}\n{tail}".strip())
            stall = now - last_seen_t
            if stall > 600.0:  # status not updated for 10 min -> remote process is dead/hung
                tail = ""
                try:
                    contents.download(f"{REMOTE_REL}/runner.log", str(log_local))
                    tail = log_local.read_text(encoding="utf-8", errors="replace")[-1500:]
                except Exception:
                    pass
                raise RuntimeError(f"remote job stalled (no status for {int(stall)} s)\n{tail}")
            time.sleep(poll_s)


def _download_outputs(contents_f, proxy, runtime, rid_map, ok_rids, chunk_bytes, workers, check):
    from concurrent.futures import ThreadPoolExecutor, as_completed
    code = (
        "import hashlib, json, pathlib\n"
        f"root = pathlib.Path({REMOTE_ROOT!r}); chunk = {chunk_bytes}\n"
        f"rids = {ok_rids!r}\n"
        "man = []\n"
        "for rid in rids:\n"
        "    for fn in ('model_out.flac', 'meta.json'):\n"
        "        src = root / 'out' / rid / fn\n"
        "        b = src.read_bytes()\n"
        "        dd = root / 'dl' / rid; dd.mkdir(parents=True, exist_ok=True)\n"
        "        parts = []\n"
        "        for i in range(0, max(1, len(b)), chunk):\n"
        "            pn = dd / f'{fn}.part_{i // chunk:05d}'; pn.write_bytes(b[i:i + chunk])\n"
        f"            parts.append({{'rel': {REMOTE_REL!r} + f'/dl/{{rid}}/{{pn.name}}', 'size': len(b[i:i + chunk])}})\n"
        "        man.append({'rid': rid, 'fn': fn, 'size': len(b), 'sha': hashlib.sha256(b).hexdigest(), 'parts': parts})\n"
        "print('AR_MANIFEST:' + json.dumps(man))\n"
    )
    out = _retry(lambda: _exec(runtime, code, timeout=300.0), "prepare download")
    man = None
    for ln in out.splitlines():
        if ln.startswith("AR_MANIFEST:"):
            man = json.loads(ln[len("AR_MANIFEST:"):])
    if man is None:
        raise RuntimeError("remote download manifest missing")
    total = sum(m["size"] for m in man)
    done_b = [0]
    lock = threading.Lock()
    tls = threading.local()

    def cc():
        key = (proxy["url"], proxy["token"])
        e = getattr(tls, "e", None)
        if e is None or e[0] != key:
            e = (key, contents_f(*key))
            tls.e = e
        return e[1]

    with tempfile.TemporaryDirectory(prefix="ar_dl_") as td:
        tasks = []
        for m in man:
            m["locals"] = []
            for i, p in enumerate(m["parts"]):
                lp = Path(td) / m["rid"] / f"{m['fn']}.{i:05d}"
                lp.parent.mkdir(parents=True, exist_ok=True)
                m["locals"].append(lp)
                tasks.append((p, lp))

        def one(t):
            check()
            p, lp = t
            _retry(lambda: cc().download(p["rel"], str(lp)), f"download {Path(p['rel']).name}")
            return p["size"]

        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(tasks)))) as pool:
            for fu in as_completed([pool.submit(one, t) for t in tasks]):
                n = fu.result()
                with lock:
                    done_b[0] += n
                    frac = done_b[0] / max(1, total)
                _emit(ev="progress", stage="download", frac=round(frac, 4),
                      detail=f"{done_b[0] / 2**20:.1f}/{total / 2**20:.1f} MB")
        for m in man:
            od = Path(rid_map[m["rid"]]["out_dir"])
            od.mkdir(parents=True, exist_ok=True)
            tmp = od / f".{m['fn']}.dl.tmp"
            with open(tmp, "wb") as f:
                for lp in m["locals"]:
                    f.write(lp.read_bytes())
            if tmp.stat().st_size != m["size"] or _sha256_file(tmp) != m["sha"]:
                tmp.unlink(missing_ok=True)
                raise RuntimeError(f"download verification failed: {m['rid']}/{m['fn']}")
            os.replace(tmp, od / m["fn"])


def _bridge_main(argv) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    cmd = argv[0] if argv else ""
    if cmd == "status":
        print(json.dumps(_bridge_status(), ensure_ascii=False))
        return 0
    if cmd == "unassign":
        all_vms = "--all" in argv[1:]
        eps = [a for a in argv[1:] if a != "--all"]
        print(json.dumps(_bridge_unassign(eps[0] if eps else None, all_vms=all_vms), ensure_ascii=False))
        return 0
    if cmd == "run":
        spec = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
        try:
            _bridge_run(spec)
            return 0
        except BaseException as exc:  # includes KeyboardInterrupt from watchdog / signals
            _emit(ev="error", error=f"{type(exc).__name__}: {exc}")
            return 2
    print(json.dumps({"error": f"unknown bridge command {cmd!r}"}))
    return 2


def _cli(argv) -> int:
    """python -m airrestore.colab_backend status | stop-all | cleanup"""
    cmd = argv[0] if argv else "status"
    if cmd == "status":
        print(json.dumps(auth_status(), ensure_ascii=False))
    elif cmd == "stop-all":
        print(json.dumps(stop_all(), ensure_ascii=False))
    elif cmd == "cleanup":
        print(json.dumps({"released": cleanup_stale(log=print)}, ensure_ascii=False))
    else:
        print("usage: python -m airrestore.colab_backend status|stop-all|cleanup")
        return 2
    return 0


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "bridge":
        sys.exit(_bridge_main(sys.argv[2:]))
    sys.exit(_cli(sys.argv[1:]))
