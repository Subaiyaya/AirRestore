"""AirRestore pipeline: AI stage (cached) + mix stage (fast, local).

AI stage : dry(native sr) -> 44.1k -> Apollo chunked OLA -> delay compensation -> model_out44
           cached as cache/<input sha256>/model_out.flac (+ meta.json)
Mix stage: r = model_out44 - dry44 ; h = DeHarsh(AirLevel(HP_fc(r))) ; back to native sr ;
           out = dry + amount * h   (dry itself is never resampled)
           AirLevel (v1.1, default on): one fixed whole-track linear-phase EQ that brings the
           restored band onto the dry's pre-cutoff spectral trend (post.air_match).
"""
import hashlib
from pathlib import Path
import json
import os
import shutil
import time

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly, firwin
from math import gcd

from . import audio_io, detect, post
MODEL_SR = 44100

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOCAL = Path(ROOT) / "config.json"
SOURCE = (Path(ROOT) / "pyproject.toml").is_file() and LOCAL.is_file() and "AIRRESTORE_HOME" not in os.environ
HOME = Path(os.environ.get("AIRRESTORE_HOME", Path.home() / ".airrestore")).expanduser().resolve()
CACHE_DIR = str((Path(ROOT) if SOURCE else HOME) / "cache")
CACHE_VERSION = 1
BUNDLED = Path(ROOT) / "apollo-c68bd80.bin"
DESKTOP = (Path(ROOT) / "python311._pth").is_file()
MODEL_DIR = Path(os.environ.get("AIRRESTORE_DESKTOP_MODELS", ROOT)) if DESKTOP else HOME
OFFICIAL = MODEL_DIR / BUNDLED.name
URL = ("https://huggingface.co/JusperLee/Apollo/resolve/"
       "c68bd80fdd9c0d93d2f4a833cb154624f660a561/pytorch_model.bin")


OT = OFFICIAL.with_name("overtone-base.safetensors")
LEW = (BUNDLED if DESKTOP else OFFICIAL).with_name("apollo-universal.ckpt")
OT_SHA = "bddbe8fb925fbce7f14025acc6b1fee1a866a19a753e3f6aa68e6af3ffba0ad2"
LEW_SHA = "11433256eca90143d32f1108d156ac756fd0201fbc69e5f736def4062fb52186"
OT_URL = ("https://huggingface.co/mrfakename/overtone/resolve/"
          "332819db0abdbb45bfcbf24c2b83fd90cc3891d9/overtone-base.safetensors")


def load_config(engine="overtone"):
    cfg = json.loads(Path(__file__).with_name("defaults.json").read_text(encoding="utf8"))
    local = json.loads(LOCAL.read_text(encoding="utf8")) if SOURCE else {}
    cfg.update(local)
    paths = {"overtone": OT, "apollo": OFFICIAL, "lew": local.get("model_path", LEW)}
    cfg.update(engine=engine, model_path=str(paths[engine]))
    cfg["model"]["feature_dim"] = 384 if engine == "lew" else 256
    return cfg


def model_hash(path):
    if Path(path) == OT:
        return OT_SHA
    if Path(path) == OFFICIAL:
        from .infer import OFFICIAL_SHA
        return OFFICIAL_SHA
    return file_sha256(path)


def ensure_model(cfg, *, repair=False):
    import tempfile
    from urllib.request import urlopen
    from .infer import OFFICIAL_SHA
    path = Path(cfg["model_path"])
    if cfg.get("engine") == "lew":
        if not path.is_file() or file_sha256(path) != LEW_SHA:
            raise ValueError("Lew Universal unavailable or SHA-256 mismatch (non-commercial only)")
        return str(path)
    if path not in (OFFICIAL, OT):
        return str(path)
    digest, url = (OT_SHA, OT_URL) if path == OT else (OFFICIAL_SHA, URL)
    if path.is_file() and fresh_sha256(path) == digest:
        return str(path)
    if path.exists() and not repair:
        raise ValueError(f"SHA-256 mismatch. Check {path} before retrying.")
    if repair:
        print(f"{cfg['engine']} 模型缺少或損毀，正在重新下載並核對 SHA-256。", flush=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        part = Path(tmp.name)
    try:
        with urlopen(url, timeout=90) as src, part.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        if fresh_sha256(part) != digest:
            raise ValueError("Download failed SHA-256 verification")
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)
    return str(path)


def verify_desktop_models():
    """Repair both bundled models, or only already downloaded models in a source install."""
    bundled = (Path(ROOT) / "python311._pth").is_file()
    for engine in ("overtone", "apollo"):
        cfg = load_config(engine)
        if bundled or Path(cfg["model_path"]).exists():
            try:
                ensure_model(cfg, repair=True)
            except (OSError, ValueError) as exc:
                raise RuntimeError(f"{engine} 模型無法通過驗證，請檢查網路和磁碟空間後重新啟動。") from exc


def make_runner(cfg):
    path = ensure_model(cfg)
    if cfg.get("engine") == "overtone":
        from .ot_runner import OvertoneRunner
        return OvertoneRunner(path, cfg.get("device", "auto"))
    from .infer import ApolloRunner
    return ApolloRunner(path, cfg.get("model"), cfg.get("device", "auto"), cfg.get("fp16", False))


# ---------------------------------------------------------------- resampling
def resample(x, sr_from, sr_to, n_out=None, precise=False):
    if sr_from == sr_to:
        y = x
    else:
        g = gcd(int(sr_from), int(sr_to))
        rate = max(sr_to, sr_from) // g
        window = ("kaiser", 14.0)
        if precise:
            window = firwin(2*120*rate+1, 1/rate, window=window).astype(np.float32)
        y = resample_poly(x, sr_to // g, sr_from // g, axis=-1, window=window).astype(np.float32, copy=False)
    if n_out is not None:
        if y.shape[-1] >= n_out:
            y = y[..., :n_out]
        else:
            y = np.pad(y, ((0, 0), (0, n_out - y.shape[-1])))
    return y


def to_model_sr(dry, sr):
    n44 = int(round(dry.shape[1] * MODEL_SR / sr))
    return resample(dry, sr, MODEL_SR, n44)


# ---------------------------------------------------------------- hashing / cache
_hash_memo = {}


def fresh_sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def file_sha256(path):
    st = os.stat(path)
    key = (os.path.abspath(path), st.st_size, st.st_mtime_ns)
    if key not in _hash_memo:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(1 << 22), b""):
                h.update(b)
        _hash_memo[key] = h.hexdigest()
    return _hash_memo[key]


def cache_dir_for(input_path):
    return os.path.join(CACHE_DIR, file_sha256(input_path)[:24])


def load_cache(input_path, model_path):
    d = cache_dir_for(input_path)
    mp = os.path.join(d, "meta.json")
    fp = os.path.join(d, "model_out.flac")
    if not (os.path.isfile(mp) and os.path.isfile(fp)):
        return None
    try:
        with open(mp, encoding="utf-8") as f:
            meta = json.load(f)
        if meta.get("version") != CACHE_VERSION or meta.get("model_sha256") != model_hash(model_path):
            return None
        if (meta.get("input_sha256") != file_sha256(input_path)
                or meta.get("audio_sha256") != fresh_sha256(fp)):
            print("音訊快取已過期或損毀，將使用原始音檔重新計算。", flush=True)
            return None
        y, sr = sf.read(fp, dtype="float32", always_2d=True)
        y /= float(meta["store_gain"])
        return y.T, meta
    except Exception:
        return None


def save_cache(input_path, model_path, y44, meta):
    d = cache_dir_for(input_path)
    os.makedirs(d, exist_ok=True)
    pk = float(np.max(np.abs(y44))) if y44.size else 0.0
    gain = 1.0 if pk < 0.99 else 0.99 / pk  # FLAC is integer: keep headroom
    sf.write(os.path.join(d, "model_out.flac"), np.ascontiguousarray((y44 * gain).T),
             MODEL_SR, format="FLAC", subtype="PCM_24")
    meta = dict(meta, version=CACHE_VERSION, store_gain=gain, input=os.path.abspath(input_path),
                audio_sha256=fresh_sha256(os.path.join(d, "model_out.flac")),
                input_sha256=file_sha256(input_path), model_sha256=model_hash(model_path),
                created=time.strftime("%Y-%m-%d %H:%M:%S"))
    with open(os.path.join(d, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    return meta


def clear_cache(input_path=None):
    """Remove one input's cache or the whole cache folder. Returns removed path."""
    d = cache_dir_for(input_path) if input_path else CACHE_DIR
    if os.path.isdir(d):
        shutil.rmtree(d)
    return d


def has_cache(input_path, model_path):
    return load_cache(input_path, model_path) is not None


# ---------------------------------------------------------------- params
DEFAULTS = {"amount": 1.0, "deharsh": 0.3, "cutoff_mode": "auto", "crossover_hz": 16000.0,
            "airmatch": True, "chunk_s": 10.0, "overlap_s": 2.0, "format": "wav24"}


def given_cutoff(params):
    """params["cutoff_hz"] (CLI --cutoff): a known cutoff that replaces the detection, e.g. the original
    song's cutoff for a UVR instrumental whose empty top band the separation model filled with flat noise.
    Returns a detect_cutoff-like dict, or None when no cutoff was given (detection runs as before)."""
    c = params.get("cutoff_hz") if params else None
    if not c:
        return None
    return {"detected": True, "cutoff_hz": float(c), "drop_db": None, "confidence": None, "given": True}


def bypassed(params, det, sr):
    return (float(params.get("amount", 1)) == 0 or sr <= 16200 or
            (params.get("cutoff_mode", "auto") != "manual" and
             (not det.get("detected") or det["cutoff_hz"] >= min(sr, MODEL_SR)/2 - 200)))


def resolve_crossover(params, det, sr):
    """Return (crossover_hz, note)."""
    nyq_lim = min(MODEL_SR / 2, sr / 2) - 100.0
    if params.get("cutoff_mode", "auto") == "manual":
        fc = float(params.get("crossover_hz", 16000.0))
        note = "手動"
    elif det and det.get("detected"):
        fc = detect.auto_crossover(det["cutoff_hz"])
        note = "自動"
    else:
        fc = 20000.0
        note = "未偵測到截斷，保留原音"
    return float(np.clip(fc, 8000.0, nyq_lim)), note


# ---------------------------------------------------------------- stages
def ai_stage(dry, sr, runner, chunk_s=10.0, overlap_s=2.0, progress=None, cancel=None):
    """Run Apollo on dry (native sr). Returns (y44 delay-compensated, meta)."""
    t0 = time.time()
    x44 = to_model_sr(dry, sr)
    if hasattr(runner, "from_native"):
        y44, info = runner.from_native(dry, sr, progress, cancel)
    else:
        y44, info = runner.process(x44, chunk_s, overlap_s, progress=progress, cancel=cancel)
    from .infer import measure_delay, shift
    lag, corr = measure_delay(x44, y44)
    y44 = shift(y44, lag)
    meta = {"delay_samples": lag, "delay_corr": round(corr, 4), "chunk_s": info["chunk_s"],
            "overlap_s": info["overlap_s"], "device": info["device"],
            "gpu_peak_mb": info.get("gpu_peak_mb"), "ai_seconds": round(time.time() - t0, 3),
            "boundaries": info.get("boundaries", []), "backend": "local"}
    return y44.astype(np.float32, copy=False), meta


def _conditioning_taps(fc, auto):
    return post.highpass_taps(fc - 18 if auto else fc, MODEL_SR, width=90 if auto else 1000)


def airmatch_on(params, cutoff_hz):
    return bool(params.get("airmatch", True)) and bool(cutoff_hz) and 5000 < cutoff_hz < MODEL_SR/2 - 250


def mix_stage(dry, sr, y44, params, crossover_hz, return_residual=False, cutoff_hz=None,
              air=None, info=None):
    """Combine dry (native sr) with the high-passed AI residual.

    residual -> HP_fc -> Auto Air Level EQ (if params["airmatch"] and a cutoff was detected)
    -> De-harsh -> x Amount. air: precomputed post.air_match() result (e.g. from the whole
    track when only a preview segment is mixed); otherwise it is measured on this signal.
    info (dict) receives info["air"] (JSON-safe) when the EQ is applied, else None."""
    n = dry.shape[1]
    x44 = to_model_sr(dry, sr)
    m = min(x44.shape[1], y44.shape[1])
    r = np.zeros_like(x44)
    np.subtract(y44[:, :m], x44[:, :m], out=r[:, :m])
    auto = bool(cutoff_hz and abs(crossover_hz - detect.auto_crossover(cutoff_hz)) < 1)
    # Short conditioning filter before the nonlinear stage. Only the final
    # native filter sets the stopband, so the two knees do not coincide.
    taps = _conditioning_taps(crossover_hz, auto)
    h = post.zero_phase_fir(r, taps)
    del r
    if airmatch_on(params, cutoff_hz) and cutoff_hz < sr/2 - 250:
        if air is None:
            air = post.air_match(x44, h, MODEL_SR, cutoff_hz, top_hz=sr / 2)
        h = post.zero_phase_fir(h, air["taps"])
    else:
        air = None
    if info is not None:
        info["air"] = post.air_info(air)
    h = post.deharsh(h, MODEL_SR, crossover_hz, float(params.get("deharsh", 0.3)))
    # Reapply the stopband after nonlinear STFT and resampling.
    h_nat = resample(h, MODEL_SR, sr, n, precise=auto)
    if auto:
        native = post.highpass_taps(crossover_hz, sr, width=30)
        h_nat = post.zero_phase_fir(h_nat, native)
        # A hard cut at a nonzero first/last sample leaks broadband energy
        # even with an ideal stopband. Fade only the added residual.
        edge = min(n // 2, int(.12 * sr))
        if edge:
            ramp = np.sin(np.linspace(0, np.pi / 2, edge)) ** 2
            h_nat[:, :edge] *= ramp
            h_nat[:, -edge:] *= ramp[::-1]
        if air is not None:
            correction = post.match_width(dry, h_nat, sr, cutoff_hz)
            if info is not None:
                info["air"]["side_mid_correction_db"] = correction
    amt = float(params.get("amount", 1.0))
    h_nat *= amt
    out = dry + h_nat
    if return_residual:
        return out, h_nat
    return out


# ---------------------------------------------------------------- high level
def get_model_out(input_path, dry, sr, runner_factory, cfg, params, progress=None,
                  cancel=None, use_cache=True):
    """Cached AI stage. runner_factory() returns an ApolloRunner (lazy)."""
    if use_cache:
        c = load_cache(input_path, cfg["model_path"])
        if c is not None:
            y44, meta = c
            meta = dict(meta, cached=True)
            return y44, meta
    y44, meta = ai_stage(dry, sr, runner_factory(), params.get("chunk_s", 10.0),
                         params.get("overlap_s", 2.0), progress=progress, cancel=cancel)
    meta = save_cache(input_path, cfg["model_path"], y44, meta)
    meta = dict(meta, cached=False)
    return y44, meta


def colab_fill_cache(input_paths, cfg, progress=None, cancel=None, chunk_s=20.0, overlap_s=2.0,
                     log=None):
    """Run the AI stage on Colab for every input lacking a cache, ONE runtime for the batch.
    Returns {input_path: {"ok", "error", "meta"}}. Never falls back to local/CPU."""
    import tempfile
    from . import colab_backend
    res, jobs, idmap = {}, [], {}
    tmp = tempfile.mkdtemp(prefix="airrestore_colab_")
    for i, p in enumerate(input_paths):
        if has_cache(p, cfg["model_path"]):
            res[p] = {"ok": True, "error": None, "meta": {"cached": True}}
            continue
        dry, sr = audio_io.decode(p, cfg.get("ffmpeg", "ffmpeg"))
        x44 = to_model_sr(dry, sr)
        jid = f"j{i}_{file_sha256(p)[:10]}"
        # FLAC 24-bit to save bandwidth; decoded lossy files often peak above 0 dBFS, and
        # clipping the model input would change its output -> lossless float WAV then
        # (remote reads with soundfile, which detects the format from the header).
        if float(np.max(np.abs(x44))) < 0.999:
            f44 = os.path.join(tmp, jid + ".flac")
            sf.write(f44, np.ascontiguousarray(x44.T), MODEL_SR, format="FLAC", subtype="PCM_24")
        else:
            f44 = os.path.join(tmp, jid + ".wav")
            sf.write(f44, np.ascontiguousarray(x44.T), MODEL_SR, format="WAV", subtype="FLOAT")
        jobs.append({"id": jid, "input_flac44": f44})
        idmap[jid] = p
    if jobs:
        out = colab_backend.run_batch(jobs, ensure_model(cfg), progress=progress, cancel=cancel,
                                      chunk_s=chunk_s, overlap_s=overlap_s,
                                      out_dir=os.path.join(tmp, "out"), log=log)
        for r in out:
            p = idmap[r["id"]]
            if not r.get("ok"):
                res[p] = {"ok": False, "error": r.get("error"), "meta": r.get("meta")}
                continue
            y, _sr = sf.read(r["model_out_flac"], dtype="float32", always_2d=True)
            meta = dict(r["meta"])
            y44 = (y.T / float(meta.get("store_gain", 1.0))).astype(np.float32)
            meta.pop("store_gain", None)
            meta["backend"] = "colab"
            meta = save_cache(p, cfg["model_path"], y44, meta)
            res[p] = {"ok": True, "error": None, "meta": meta}
    shutil.rmtree(tmp, ignore_errors=True)
    return res


class ImportError_(ValueError):
    """An externally computed model_out failed validation (wrong sr / channels / length / alignment)."""


def import_model_out(input_path, model_out_path, cfg, store_gain=1.0, src_meta=None, dry=None, sr=None,
                     max_len_diff=64, min_corr=0.5):
    """Validate an Apollo output computed elsewhere (e.g. VocalTuneAgent's Colab step [F]) and write it
    into this input's cache, so render/preview use it exactly like a local AI result.

    model_out_path: 44.1 kHz audio of (delay-compensated model_out * store_gain), same channels as the
    input, length = the input resampled to 44.1 kHz (+-max_len_diff samples, then trimmed/padded).
    Alignment is checked with the same 1-8 kHz cross-correlation the AI stage uses: the lag must be 0
    and the correlation >= min_corr. Returns the cache meta. Raises ImportError_ on any mismatch."""
    if dry is None:
        dry, sr = audio_io.decode(input_path, cfg.get("ffmpeg", "ffmpeg"))
    y, ysr = sf.read(model_out_path, dtype="float32", always_2d=True)
    if int(ysr) != MODEL_SR:
        raise ImportError_(f"model_out 取樣率 {ysr} Hz，需要 {MODEL_SR} Hz")
    gain = float(store_gain or 1.0)
    y = (y.T / gain).astype(np.float32)
    x44 = to_model_sr(dry, sr)
    if y.shape[0] != x44.shape[0]:
        raise ImportError_(f"model_out 聲道數 {y.shape[0]} 與輸入 {x44.shape[0]} 不同")
    len_diff = int(y.shape[1] - x44.shape[1])
    if abs(len_diff) > max_len_diff:
        raise ImportError_(f"model_out 長度 {y.shape[1]} 與輸入（44.1 kHz）{x44.shape[1]} 差 {len_diff} samples")
    if len_diff > 0:
        y = y[:, :x44.shape[1]]
    elif len_diff < 0:
        y = np.pad(y, ((0, 0), (0, -len_diff)))
    if not np.isfinite(y).all():
        raise ImportError_("model_out 含 NaN/Inf")
    from .infer import measure_delay, shift
    lag, corr = measure_delay(x44, y)
    if lag != 0 or corr < min_corr:
        raise ImportError_(f"model_out 與輸入沒有對齊（延遲 {lag} samples，相關 {corr:.3f}）")
    sm = dict(src_meta or {})
    sm.pop("store_gain", None)
    meta = dict(sm, imported=True, imported_from=os.path.abspath(model_out_path),
                backend=sm.get("backend", "external"),
                import_check={"lag": int(lag), "corr": round(float(corr), 4), "len_diff": len_diff})
    return save_cache(input_path, cfg["model_path"], y, meta)


def render_file(input_path, output_path, params, runner_factory, cfg, progress=None,
                cancel=None, use_cache=True, model_out=None):
    """Full render. model_out=(y44, meta) may be supplied (e.g. from Colab)."""
    t0 = time.time()
    dry, sr = audio_io.decode(input_path, cfg.get("ffmpeg", "ffmpeg"))
    det = given_cutoff(params) or detect.detect_cutoff(dry, sr)
    fc, note = resolve_crossover(params, det, sr)

    def p_ai(frac, el):
        if progress:
            progress("ai", frac, el)

    skip = bypassed(params, det, sr)
    if skip:
        meta = {"backend": "bypass", "delay_samples": 0, "ai_seconds": 0.0}
        note = "保留原音"
    elif model_out is None:
        y44, meta = get_model_out(input_path, dry, sr, runner_factory, cfg, params, p_ai,
                                  cancel, use_cache)
    else:
        y44, meta = model_out
    t1 = time.time()
    if progress:
        progress("mix", 0.0, 0.0)
    mi = {}
    cut = det.get("cutoff_hz") if det.get("detected") else None
    out = dry if skip else mix_stage(dry, sr, y44, params, fc, cutoff_hz=cut, info=mi)
    wr = audio_io.write(output_path, out, sr, params.get("format", "wav24"), bypass=skip)
    t2 = time.time()
    dur = dry.shape[1] / sr
    stats = {
        "bypassed": skip, "output": os.path.abspath(output_path), "sr": sr, "channels": dry.shape[0],
        "duration_s": round(dur, 3), "input_samples": dry.shape[1], "output_samples": out.shape[1],
        "cutoff_hz": det.get("cutoff_hz"), "detected": det.get("detected"),
        "crossover_hz": fc, "crossover_note": note, "airmatch": mi.get("air"),
        "delay_samples": meta.get("delay_samples"),
        "cached": meta.get("cached", False), "backend": meta.get("backend", "local"),
        "device": meta.get("device"), "gpu_peak_mb": meta.get("gpu_peak_mb"),
        "ai_seconds": meta.get("ai_seconds") if not meta.get("cached") else 0.0,
        "mix_seconds": round(t2 - t1, 3), "total_seconds": round(t2 - t0, 3),
        "realtime_x": round(dur / max(t2 - t0, 1e-6), 2), **wr,
    }
    if det.get("given"):
        stats["cutoff_source"] = "given"
    return stats


_air_memo = {}


def air_curve_full(input_path, dry, sr, y44, crossover_hz, cutoff_hz):
    """Whole-track Auto Air Level curve (memoized per input content / crossover / cutoff)."""
    key = (file_sha256(input_path), round(float(crossover_hz), 1), round(float(cutoff_hz), 1), sr)
    if key not in _air_memo:
        x44 = to_model_sr(dry, sr)
        m = min(x44.shape[1], y44.shape[1])
        r = np.zeros_like(x44)
        np.subtract(y44[:, :m], x44[:, :m], out=r[:, :m])
        auto = abs(crossover_hz - detect.auto_crossover(cutoff_hz)) < 1
        h = post.zero_phase_fir(r, _conditioning_taps(crossover_hz, auto))
        if len(_air_memo) > 8:
            _air_memo.pop(next(iter(_air_memo)))
        _air_memo[key] = post.air_match(x44, h, MODEL_SR, cutoff_hz, top_hz=sr / 2)
    return _air_memo[key]


def preview(input_path, start_s, params, runner_factory, cfg, dur_s=20.0, dry_full=None,
            sr=None, det=None):
    """Return dict with dry/processed/residual segments (native sr) + spectra."""
    if dry_full is None:
        dry_full, sr = audio_io.decode(input_path, cfg.get("ffmpeg", "ffmpeg"))
    det = given_cutoff(params) or det or detect.detect_cutoff(dry_full, sr)
    fc, note = resolve_crossover(params, det, sr)
    n = dry_full.shape[1]
    s = int(np.clip(start_s, 0, max(0.0, n / sr - dur_s)) * sr)
    e = min(n, s + int(dur_s * sr))
    ctx = int((float(params.get("overlap_s", 2.0)) + 0.5) * sr)
    a, b = max(0, s - ctx), min(n, e + ctx)
    seg = dry_full[:, a:b]
    skip = bypassed(params, det, sr)
    c = None if skip else load_cache(input_path, cfg["model_path"])
    cut = det.get("cutoff_hz") if det.get("detected") else None
    air = None
    if skip:
        note = "保留原音"
        meta, cached = {"delay_samples": 0}, False
    elif c is not None:
        y44_full, meta = c
        if airmatch_on(params, cut) and cut < sr/2 - 250:  # same whole-track curve the render will use
            air = air_curve_full(input_path, dry_full, sr, y44_full, fc, cut)
        a44 = int(round(a * MODEL_SR / sr))
        n44 = int(round(seg.shape[1] * MODEL_SR / sr))
        y44 = y44_full[:, a44:a44 + n44]
        if y44.shape[1] < n44:
            y44 = np.pad(y44, ((0, 0), (0, n44 - y44.shape[1])))
        cached = True
    else:
        y44, meta = ai_stage(seg, sr, runner_factory(), params.get("chunk_s", 10.0),
                             params.get("overlap_s", 2.0))
        cached = False
    mi = {}
    out, res = (seg, np.zeros_like(seg)) if skip else mix_stage(seg, sr, y44, params, fc, return_residual=True, cutoff_hz=cut, air=air,
                         info=mi)
    i0, i1 = s - a, s - a + (e - s)
    d_seg, o_seg, r_seg = seg[:, i0:i1], out[:, i0:i1], res[:, i0:i1]
    if not skip:
        o_seg, _ = audio_io.protect(o_seg)
    f1, s1 = detect.long_term_spectrum(d_seg, sr, 4096)
    _, s2 = detect.long_term_spectrum(o_seg, sr, 4096)
    fx, dy = detect.spectrum_for_plot(f1, detect.smooth(s1, 9), sr)
    _, oy = detect.spectrum_for_plot(f1, detect.smooth(s2, 9), sr)
    return {"sr": sr, "start_s": s / sr, "dry": d_seg, "out": o_seg, "res": r_seg,
            "crossover_hz": fc, "crossover_note": note, "cached": cached,
            "airmatch": mi.get("air"), "airmatch_scope": None if mi.get("air") is None else ("full" if air is not None else "segment"),
            "delay_samples": meta.get("delay_samples"),
            "spectrum": {"freqs": fx, "dry": dy, "out": oy},
            "peak_dbfs": audio_io.peak_dbfs(o_seg)}


def analyze(input_path, cfg):
    dry, sr = audio_io.decode(input_path, cfg.get("ffmpeg", "ffmpeg"))
    det = detect.detect_cutoff(dry, sr)
    fx, fy = detect.spectrum_for_plot(det["freqs"], det["spectrum_db"], sr)
    xo = detect.auto_crossover(det["cutoff_hz"]) if det["detected"] else None
    info = {"path": os.path.abspath(input_path), "sr": sr, "channels": int(dry.shape[0]),
            "duration_s": round(dry.shape[1] / sr, 3), "detected": det["detected"],
            "cutoff_hz": det["cutoff_hz"], "confidence": round(det["confidence"], 3),
            "drop_db": round(det["drop_db"], 1), "crossover_auto_hz": xo,
            "peak_dbfs": round(audio_io.peak_dbfs(dry), 2),
            "spectrum": {"freqs": fx, "dry": fy}}
    return info, dry, sr, det
