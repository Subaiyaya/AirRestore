"""One upload, one private response. Desktop URLs use a separate, explicit entry point."""
import json
import tempfile
import threading
from urllib.parse import unquote
from pathlib import Path

import numpy as np
import soundfile as sf

from . import audio_io, detect, pipeline, links


def options(headers):
    params = json.loads(headers.get("X-Settings", "{}"))
    if set(params) - {"amount", "deharsh", "airmatch", "format", "crossover_hz", "cutoff_mode"}:
        raise ValueError("options")
    for k, a, b in (("amount", 0, 1.5), ("deharsh", 0, 1), ("crossover_hz", 8000, 22000)):
        if k in params and not a <= float(params[k]) <= b:
            raise ValueError("range")
    if params.get("format", "wav24") not in audio_io.FORMATS:
        raise ValueError("format")
    return dict(pipeline.DEFAULTS, **params)


def spectrum(x, sr):
    freq, db = detect.long_term_spectrum(x, sr)
    return detect.spectrum_for_plot(freq, db, sr, npts=480, fmin=100)


def process(folder, source, params, public, cfg, factory, progress):
    if public:
        info = sf.info(source)
        if (info.format != "WAV" or info.subtype not in ("PCM_16", "PCM_24", "FLOAT")
                or info.samplerate not in (44100, 48000) or not 1 <= info.channels <= 2
                or not 0 < info.frames <= 20 * info.samplerate):
            raise ValueError("clip")
        x, sr = sf.read(source, dtype="float32", always_2d=True)
        x = x.T
    else:
        x, sr = audio_io.decode(source, cfg.get("ffmpeg", "ffmpeg"))
    if x.shape[0] not in (1, 2) or not x.size or not np.isfinite(x).all():
        raise ValueError("clip")
    det = detect.detect_cutoff(x, sr)
    progress("check", 0)
    if not pipeline.bypassed(params, det, sr):
        import torch
        gpu = torch.cuda.is_available() and cfg.get("device") != "cpu"
        if public or not pipeline.has_cache(source, cfg["model_path"]):
            progress("ai", 0, round(3 + x.shape[-1] / sr * (.7 if gpu else 7.2)))
    result = folder / ("output" + audio_io.FORMATS[params["format"]][2])
    ai = None
    if public and not pipeline.bypassed(params, det, sr):
        ai = pipeline.ai_stage(x, sr, factory(), progress=lambda f, t: progress("ai", f))
    stats = pipeline.render_file(source, result, params, factory, cfg,
                                 lambda stage, f, t: progress(stage, f), model_out=ai)
    if params["format"] == "mp3":
        decoded, rate = sf.read(result, dtype="float32", always_2d=True)
        y = decoded.T
        if rate != sr:
            y = pipeline.resample(y, rate, sr, n_out=x.shape[1], precise=True)
        if y.shape != x.shape:
            raise ValueError("MP3 length mismatch")
    else:
        y, _ = audio_io.decode(result)
    f, before = spectrum(x, sr)
    _, after = spectrum(y, sr)
    dry = folder / "original.wav"
    sf.write(dry, x.T, sr, subtype="FLOAT")
    meta = {k: stats.get(k) for k in ("cutoff_hz", "crossover_hz", "bypassed", "true_peak_dbtp",
            "gain_db", "sr", "input_samples", "output_samples", "delay_samples", "cached")}
    from scipy.signal import welch
    def power(signal):
        hz, values = welch(signal, sr, nperseg=min(8192, signal.shape[-1]))
        return float(values[:, (hz >= 80) & (hz < 14000)].sum())
    baseline = power(x)
    meta["null_db"] = round(10 * np.log10(max(power(y-x)/baseline, 1e-16)), 1) if baseline else None
    meta["band_loss"] = bool(stats.get("band_loss") and not stats.get("bypassed"))
    meta["output_sr"] = stats.get("output_sr", sr)
    meta.update(freq=f, before=before, after=after, dry=dry.stat().st_size,
                size=result.stat().st_size, ext=result.suffix, done=True)
    return meta, dry, result


# A short public queue bounds memory. All uploads reside in private temporary directories.
slots = threading.BoundedSemaphore(3)


def handle(handler, public, cfg, factory, lock, *, remote=False, save_local=False):
    import shutil
    try:
        size = int(handler.headers.get("Content-Length", "0"))
        ext = handler.headers.get("X-Extension", "").lower()
        params = options(handler.headers)
        engine = handler.headers.get("X-Model", "overtone")
        if engine not in (("overtone",) if public else ("overtone", "apollo", "lew")):
            raise ValueError("model")
        if not public:
            cfg = pipeline.load_config(engine)
            local_factory = factory
            factory = lambda: local_factory(cfg)
        if save_local:
            if public:
                raise ValueError("desktop only")
            destination = links.OUTPUT
        if remote:
            if public or not 0 < size <= 16384:
                raise ValueError("desktop only")
            destination = links.OUTPUT
        elif ext not in ({"wav"} if public else {"wav","flac","aif","aiff","opus","m4a","ogg","aac","mp3","webm"}):
            raise ValueError("extension")
        if not 0 < size <= (8 if public else 256) * 1024**2:
            raise ValueError("size")
    except (TypeError, ValueError, OverflowError):
        return handler.send_error(400)
    if not slots.acquire(blocking=False):
        return handler.send_error(429)

    def emit(data):
        try:
            handler.wfile.write((json.dumps(data, default=float, allow_nan=False) + "\n").encode())
            handler.wfile.flush()
        except (ConnectionError, TimeoutError) as exc:
            # A disconnected error response is already terminal. Progress must
            # propagate through tool preparation without a second error write.
            if "error" not in data:
                raise links.ClientDisconnected() from exc

    try:
        handler.send_response(200)
        handler.send_header("Content-Type", "application/octet-stream")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Accel-Buffering", "no")
        handler.send_header("Connection", "close")
        handler.end_headers()
        handler.close_connection = True
        with tempfile.TemporaryDirectory(prefix="airrestore-") as tmp:
            folder = Path(tmp)
            handler.connection.settimeout(120)
            if remote:
                url = handler.rfile.read(size).decode("utf-8")
                source, original = links.prepare(url, folder, emit)
            else:
                source = folder / ("input." + ext)
                with source.open("wb") as dst:
                    while size:
                        data = handler.rfile.read(min(size, 1024**2))
                        if not data:
                            return
                        dst.write(data)
                        size -= len(data)
            emit({"stage": "wait"})
            with lock:
                meta, dry, result = process(folder, source, params, public, cfg, factory,
                    lambda stage, f, eta=None: emit({"stage": stage, "fraction": f, "eta": eta}))
            if remote or save_local:
                emit({"stage": "saving"})
                title = links.media_title(folder) if remote else ""
                stem = title or unquote(handler.headers.get("X-Track", ""))
                meta["saved"], meta["filename"] = links.save(
                    destination, original if remote else None, result, stem,
                    handler.headers.get("X-Suffix") == "1")
                meta["stem"] = links.output_name(stem, "")
                meta["folderKey"] = links.remember(meta["saved"])
            emit(meta)
            for path in (dry, result):
                with path.open("rb") as src:
                    shutil.copyfileobj(src, handler.wfile)
    except links.LinkError as exc:
        emit({"error": str(exc)})
    except (ConnectionError, TimeoutError):
        return
    except Exception as exc:
        emit({"error": "clip" if isinstance(exc, (ValueError, sf.LibsndfileError)) else "process"})
    finally:
        slots.release()



def art(handler, url):
    name = url.removeprefix("/art/")
    if name == "logo-light.svg":
        pass
    elif not name.endswith(".png") or not name[:-4].replace("_", "").replace("-", "").isalnum():
        return handler.send_error(404)
    path = Path(__file__).with_name("web") / "art" / name
    if not path.is_file():
        return handler.send_error(404)
    handler.send_response(200)
    handler.send_header("Content-Type", "image/svg+xml" if name.endswith(".svg") else "image/png")
    handler.send_header("Content-Length", str(path.stat().st_size))
    handler.end_headers()
    handler.wfile.write(path.read_bytes())
