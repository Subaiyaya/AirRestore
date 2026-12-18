"""AirRestore local web UI server (standard library only + the airrestore package).

python -m airrestore.server [--port 8765] [--no-browser]
"""
import argparse
import io
import json
import os
import sys
import threading
import shutil
import time
import traceback
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import numpy as np
import soundfile as sf

from . import audio_io, detect, pipeline
from .infer import Cancelled

WEB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
CFG = pipeline.load_config()

_runner = {}
_runner_lock = threading.Lock()   # one AI job on the local GPU at a time
_audio = {}                       # path -> (mtime, dry, sr, det)
_audio_lock = threading.Lock()
_previews = {}                    # id -> {kind: wav bytes}
_jobs = {}
_colab_status = {"t": 0, "v": None}


def runner_factory(cfg=None):
    cfg = cfg or CFG
    if _runner.get("path") != cfg["model_path"]:
        _runner.clear()
        _runner["r"] = pipeline.make_runner(cfg)
        _runner["path"] = cfg["model_path"]
    return _runner["r"]


def get_audio(path):
    path = os.path.abspath(path)
    mt = os.path.getmtime(path)
    with _audio_lock:
        e = _audio.get(path)
        if e and e[0] == mt:
            return e[1], e[2], e[3]
    dry, sr = audio_io.decode(path, CFG.get("ffmpeg", "ffmpeg"))
    det = detect.detect_cutoff(dry, sr)
    with _audio_lock:
        if len(_audio) >= 3:
            _audio.pop(next(iter(_audio)))
        _audio[path] = (mt, dry, sr, det)
    return dry, sr, det


def wav_bytes(x, sr):
    b = io.BytesIO()
    sf.write(b, np.ascontiguousarray(x.T), sr, format="WAV", subtype="FLOAT")
    return b.getvalue()


def default_output(inp, fmt="wav24"):
    stem = os.path.splitext(os.path.abspath(inp))[0]
    return stem + "_AirRestore" + audio_io.FORMATS.get(fmt, audio_io.FORMATS["wav24"])[2]


# ------------------------------------------------------------------ native dialogs
_dialog_lock = threading.Lock()


def native_dialog(kind, initial=None, fmt="wav24"):
    res = {}

    def run():
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            if kind == "output":
                ext = audio_io.FORMATS.get(fmt, audio_io.FORMATS["wav24"])[2]
                init = initial or ""
                p = filedialog.asksaveasfilename(
                    parent=root, title="選擇輸出檔案", defaultextension=ext,
                    initialdir=os.path.dirname(init) or None, initialfile=os.path.basename(init) or None,
                    filetypes=[("WAV", "*.wav"), ("FLAC", "*.flac"), ("MP3", "*.mp3")])
            else:
                p = filedialog.askopenfilename(
                    parent=root, title="選擇輸入音檔",
                    initialdir=os.path.dirname(initial) if initial else None,
                    filetypes=[("音檔", "*.m4a *.webm *.opus *.mp3 *.wav *.flac *.aac *.ogg *.mp4"),
                               ("所有檔案", "*.*")])
            res["path"] = os.path.normpath(p) if p else ""
        finally:
            root.destroy()

    with _dialog_lock:
        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join()
    return res.get("path", "")


# ------------------------------------------------------------------ jobs
class Job:
    def __init__(self, items, params, backend):
        self.id = uuid.uuid4().hex[:12]
        self.items = items          # [{"in","out"}]
        self.params = params
        self.backend = backend
        self.state = "running"      # running / done / error / cancelled
        self.stage = "準備中"
        self.stage_frac = 0.0
        self.frac = 0.0
        self.eta_s = None
        self.t0 = time.time()
        self.stage_t0 = time.time()
        self.current = 0
        self.results = []
        self.error = None
        self.colab_failed = False
        self.cancel_flag = threading.Event()
        self.log = []

    def set_stage(self, stage, frac):
        if stage != self.stage:
            self.stage, self.stage_t0 = stage, time.time()
        self.stage_frac = float(frac)
        el = time.time() - self.stage_t0
        self.eta_s = el * (1 - frac) / frac if 0.02 < frac < 1 else None

    def to_dict(self):
        return {"id": self.id, "state": self.state, "stage": self.stage,
                "stage_frac": round(self.stage_frac, 4), "frac": round(self.frac, 4),
                "eta_s": None if self.eta_s is None else round(self.eta_s, 1),
                "elapsed_s": round(time.time() - self.t0, 1), "current": self.current,
                "n_items": len(self.items), "results": self.results, "error": self.error,
                "colab_failed": self.colab_failed, "backend": self.backend, "log": self.log[-8:]}


COLAB_STAGE = {"start": "啟動 Colab 執行階段", "upload": "上傳", "infer": "AI 推論",
               "download": "下載", "done": "Colab 完成"}


def run_job(job):
    p = job.params
    cancel = job.cancel_flag.is_set
    n = len(job.items)
    try:
        if job.backend == "colab":
            def cprog(stage, frac, jid=None, detail=""):
                job.set_stage(COLAB_STAGE.get(stage, stage), frac or 0.0)
                job.frac = 0.85 * {"start": 0.0, "upload": 0.15, "infer": 0.35, "download": 0.8,
                                   "done": 1.0}.get(stage, 0) + 0.85 * 0.2 * (frac or 0) * (stage == "infer")
            try:
                paths = []
                for it in job.items:
                    dry, sr, det = get_audio(it["in"])
                    if not pipeline.bypassed(p, pipeline.given_cutoff(p) or det, sr):
                        paths.append(it["in"])
                res = pipeline.colab_fill_cache(paths, CFG, cprog, cancel,
                                                chunk_s=float(CFG.get("colab_chunk_seconds", 20.0)),
                                                overlap_s=float(p.get("overlap_s", 2.0)),
                                                log=lambda m: job.log.append(str(m))) if paths else {}
            except Cancelled:
                raise
            except Exception as e:
                job.colab_failed = True
                raise RuntimeError(f"Colab 失敗：{e}")
            bad = {k: v for k, v in res.items() if not v["ok"]}
            if bad:
                job.colab_failed = True
                raise RuntimeError("Colab 失敗：" + "; ".join(f"{os.path.basename(k)}: {v['error']}"
                                                          for k, v in bad.items()))
        for i, it in enumerate(job.items):
            job.current = i
            if cancel():
                raise Cancelled()

            def lprog(stage, frac, el, i=i):
                if stage == "ai":
                    job.set_stage(f"AI 推論（本機 GPU）{i + 1}/{n}", frac)
                else:
                    job.set_stage(f"混合與寫檔 {i + 1}/{n}", 0.5)
                base = 0.85 if job.backend == "colab" else 0.0
                span = (1 - base) / n
                job.frac = base + span * (i + (0.9 * frac if stage == "ai" else 0.95))

            if job.backend == "colab":
                lprog("mix", 0.0, 0.0)
                st = pipeline.render_file(it["in"], it["out"], p, _no_local_runner, CFG, lprog,
                                          cancel, use_cache=True)
            else:
                with _runner_lock:
                    st = pipeline.render_file(it["in"], it["out"], p, runner_factory, CFG, lprog,
                                              cancel, use_cache=True)
            st["input"] = os.path.abspath(it["in"])
            if job.backend == "colab" and not st.get("bypassed"):
                m = res.get(it["in"], {}).get("meta") or {}
                if not m.get("cached"):  # AI ran on Colab in this job
                    st["cached"] = False
                    st["ai_seconds"] = m.get("ai_seconds") or 0.0
                    st["device"] = m.get("gpu_name") or "Colab GPU"
            job.results.append(st)
        job.frac, job.stage, job.state, job.stage_frac, job.eta_s = 1.0, "完成", "done", 1.0, None
    except Cancelled:
        job.state, job.stage = "cancelled", "已取消"
    except Exception as e:
        job.state, job.error = "error", str(e)
        job.log.append(traceback.format_exc()[-1500:])


def _no_local_runner():
    raise RuntimeError("快取遺失：Colab 結果未寫入快取（不會自動改用本機）")


# ------------------------------------------------------------------ HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "AirRestore/1.5"

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False, default=float).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}

    def _local(self):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        return (host in {f"127.0.0.1:{port}", f"localhost:{port}"}
                and self.headers.get("Origin") in (None, "http://" + host))

    def do_GET(self):
        if not self._local():
            return self._send(403, {"error": "local access only"})
        u = urlparse(self.path).path
        try:
            if u.startswith("/art/"):
                from .quick import art
                return art(self, u)
            if u in ("/", "/quick"):
                with open(os.path.join(WEB, "quick.html"), "rb") as f:
                    html = f.read()
                if os.path.isfile(pipeline.load_config("lew")["model_path"]):
                    html = html.replace(b'data-lew="0"', b'data-lew="1"')
                if not shutil.which(CFG.get("ffmpeg", "ffmpeg")):
                    html = html.replace(b'data-public="0"', b'data-public="0" data-decode="browser"')
                return self._send(200, html, "text/html; charset=utf-8")
            if u in ("/classic", "/index.html"):
                with open(os.path.join(WEB, "index.html"), "rb") as f:
                    return self._send(200, f.read(), "text/html; charset=utf-8")
            if u.startswith("/api/preview/"):
                _, _, _, pid, kind = u.split("/")
                data = _previews.get(pid, {}).get(kind.replace(".wav", ""))
                if data is None:
                    return self._send(404, {"error": "not found"})
                return self._send(200, data, "audio/wav")
            if u.startswith("/api/job/"):
                j = _jobs.get(u.split("/")[3])
                return self._send(200, j.to_dict()) if j else self._send(404, {"error": "no job"})
            if u == "/api/status":
                return self._send(200, status())
            return self._send(404, {"error": "not found"})
        except ConnectionError:
            return
        except Exception as e:
            return self._send(500, {"error": str(e)})

    def do_POST(self):
        if self.path in ("/link", "/link/update", "/link/folder", "/link/list", "/link/open", "/link/file"):
            if (not self._local() or self.headers.get("Origin") != "http://" + self.headers.get("Host", "")
                    or self.headers.get_content_type() != "application/octet-stream"):
                return self._send(403, {"error": "local only"})
            from . import quick, links
            if self.path == "/link/file":
                return quick.handle(self, False, CFG, runner_factory, _runner_lock, save_local=True)
            if self.path == "/link":
                return quick.handle(self, False, CFG, runner_factory, _runner_lock, remote=True)
            try:
                if self.path in ("/link/list", "/link/open"):
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= 16384:
                        raise ValueError("size")
                    payload = self.rfile.read(size).decode("utf8")
                    if self.path == "/link/open":
                        links.open_saved(payload)
                        return self._send(200, {"ok": True})
                    return self._send(200, links.playlist(payload, details=True))
                if self.path == "/link/folder":
                    with _dialog_lock:
                        return self._send(200, {"folder": links.choose_folder()})
                with links.tools.LOCK:
                    version = links.tools.downloader(links.ROOT, update=True).name
                return self._send(200, {"version": version})
            except Exception:
                return self._send(400, {"error": "toolError"})
        if self._local() and self.path == "/quick" and self.headers.get_content_type() == "application/octet-stream":
            from .quick import handle
            return handle(self, False, CFG, runner_factory, _runner_lock)
        if not self._local() or self.headers.get_content_type() != "application/json":
            return self._send(403, {"error": "local JSON requests only"})
        u = urlparse(self.path).path
        try:
            d = self._json()
            if u == "/api/browse":
                return self._send(200, {"path": native_dialog(d.get("kind", "input"), d.get("initial"),
                                                              d.get("format", "wav24"))})
            if u == "/api/analyze":
                return self._send(200, analyze(d["path"]))
            if u == "/api/preview":
                return self._send(200, preview(d))
            if u == "/api/render":
                return self._send(200, start_render(d))
            if u.startswith("/api/job/") and u.endswith("/cancel"):
                j = _jobs.get(u.split("/")[3])
                if j:
                    j.cancel_flag.set()
                return self._send(200, {"ok": bool(j)})
            if u == "/api/cache/clear":
                pth = d.get("path")
                removed = pipeline.clear_cache(pth if pth else None)
                return self._send(200, {"ok": True, "removed": removed})
            if u == "/api/default_output":
                return self._send(200, {"path": default_output(d["path"], d.get("format", "wav24"))})
            return self._send(404, {"error": "not found"})
        except ConnectionError:
            return
        except Exception as e:
            return self._send(400, {"error": str(e)})


def status():
    import torch
    st = {"legacy": pipeline.SOURCE, "device": "cuda" if torch.cuda.is_available() else "cpu",
          "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None,
          "model_path": CFG["model_path"], "model_exists": os.path.isfile(CFG["model_path"])}
    if time.time() - _colab_status["t"] > 300:
        try:
            from . import colab_backend
            _colab_status["v"] = colab_backend.auth_status()
        except Exception as e:
            _colab_status["v"] = {"ok": False, "detail": str(e)}
        _colab_status["t"] = time.time()
    st["colab"] = _colab_status["v"]
    return st


def analyze(path):
    dry, sr, det = get_audio(path)
    fx, fy = detect.spectrum_for_plot(det["freqs"], det["spectrum_db"], sr)
    xo = detect.auto_crossover(det["cutoff_hz"]) if det["detected"] else None
    c = pipeline.load_cache(path, CFG["model_path"])
    air = None
    if c is not None and det["detected"]:
        # with an AI cache the whole-track Auto Air Level curve can be shown right away
        # (auto crossover; preview / render report the curve for the actual settings)
        try:
            from . import post
            air = post.air_info(pipeline.air_curve_full(path, dry, sr, c[0], pipeline.resolve_crossover(
                {"cutoff_mode": "auto"}, det, sr)[0], det["cutoff_hz"]))
        except Exception:
            air = None
    return {"path": os.path.abspath(path), "sr": sr, "channels": int(dry.shape[0]),
            "duration_s": round(dry.shape[1] / sr, 3), "detected": det["detected"],
            "cutoff_hz": det["cutoff_hz"], "confidence": round(det["confidence"], 3),
            "crossover_auto_hz": xo, "airmatch": air,
            "peak_dbfs": round(audio_io.peak_dbfs(dry), 2), "cached": c is not None,
            "default_output": default_output(path), "spectrum": {"freqs": fx, "dry": fy}}


def preview(d):
    path, params = d["path"], dict(pipeline.DEFAULTS, **(d.get("params") or {}))
    dry, sr, det = get_audio(path)
    with _runner_lock:
        pv = pipeline.preview(path, float(d.get("start", 0)), params, runner_factory, CFG,
                              dry_full=dry, sr=sr, det=det)
    pid = uuid.uuid4().hex[:10]
    if len(_previews) > 6:
        _previews.pop(next(iter(_previews)))
    _previews[pid] = {k: wav_bytes(pv[k], sr) for k in ("dry", "out", "res")}
    return {"id": pid, "sr": sr, "start_s": pv["start_s"], "crossover_hz": pv["crossover_hz"],
            "crossover_note": pv["crossover_note"], "cached": pv["cached"],
            "airmatch": pv["airmatch"], "airmatch_scope": pv["airmatch_scope"],
            "peak_dbfs": round(pv["peak_dbfs"], 2), "spectrum": pv["spectrum"],
            "urls": {k: f"/api/preview/{pid}/{k}.wav" for k in ("dry", "out", "res")}}


def start_render(d):
    params = dict(pipeline.DEFAULTS, **(d.get("params") or {}))
    items = d.get("items") or []
    if not items:
        raise ValueError("佇列是空的")
    for it in items:
        if not os.path.isfile(it["in"]):
            raise ValueError(f"找不到輸入檔：{it['in']}")
        if not it.get("out"):
            it["out"] = default_output(it["in"], params.get("format", "wav24"))
        if os.path.normcase(os.path.realpath(it["out"])) == os.path.normcase(os.path.realpath(it["in"])):
            raise ValueError("輸出不能覆蓋輸入檔")
    backend = d.get("backend", "local")
    job = Job(items, params, backend)
    _jobs[job.id] = job
    threading.Thread(target=run_job, args=(job,), daemon=True).start()
    return job.to_dict()


def main(argv=None, *, card=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=int(CFG.get("port", 8765)))
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    from . import links
    if card:
        card.report("核對模型 SHA-256  ·  Checking models")
    pipeline.verify_desktop_models()
    if card:
        card.report("檢查下載工具  ·  Checking tools")
    links.tools.verify_cached(links.ROOT)
    host = "127.0.0.1"
    srv = ThreadingHTTPServer((host, a.port), Handler)
    srv.daemon_threads = True
    url = f"http://{host}:{a.port}/"
    print(f"AirRestore 已啟動：{url}（關閉此視窗即停止）", flush=True)
    if card:
        card.ready(srv, url)
    if not a.no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        # make sure no Colab runtime outlives the server
        for j in _jobs.values():
            j.cancel_flag.set()
        try:
            from . import colab_backend
            colab_backend.cleanup_stale()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
