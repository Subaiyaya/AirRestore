"""Acceptance measurements 2-8 and 11. Writes tests/out/acceptance.json.

Run: .venv\\Scripts\\python.exe tests\\run_acceptance.py
"""
import ctypes
import json
import os
import shutil
import sys
import time

import numpy as np
from scipy.signal import welch, get_window

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from airrestore import audio_io, detect, pipeline, post  # noqa: E402
from airrestore.infer import ApolloRunner, MODEL_SR  # noqa: E402

T = os.path.join(ROOT, "tests")
OUT = os.path.join(T, "out")
os.makedirs(OUT, exist_ok=True)
REF = os.path.join(T, "ref_fullband.wav")
FILES = {"aac": os.path.join(T, "ref_aac128.m4a"), "opus": os.path.join(T, "ref_opus128.opus")}
R = {}


def psd(x, sr):
    f, p = welch(x.astype(np.float64), sr, nperseg=8192, axis=-1)
    return f, p.mean(0)


def true_cliff(ref, sr_ref, dry, sr):
    """Independent ground truth: lowest f >= 8 kHz where codec/ref PSD ratio stays < -20 dB
    up to 21.5 kHz (100 Hz smoothing)."""
    fr, pr = psd(ref, sr_ref)
    fd, pd = psd(dry, sr)
    pdi = np.interp(fr, fd, pd)
    ratio = detect.smooth(10 * np.log10((pdi + 1e-30) / (pr + 1e-30)), round(100 / (fr[1] - fr[0])))
    m = (fr >= 8000) & (fr <= 21500)
    idx = np.nonzero(m)[0]
    ok = ratio[idx] < -20
    # last False -> cliff just above it
    bad = np.nonzero(~ok)[0]
    k = idx[bad[-1] + 1] if len(bad) and bad[-1] + 1 < len(idx) else idx[0]
    return float(fr[k])


def band_db(x, sr, lo, hi):
    f, p = psd(x, sr)
    m = (f >= lo) & (f < hi)
    return float(10 * np.log10(np.sum(p[m]) * (f[1] - f[0]) + 1e-30))


def null_test(out, dry, sr, fc):
    """Energy of (out-dry) below fc-1k relative to dry in the same band (Blackman-Harris FFT)."""
    n = dry.shape[1]
    w = get_window("blackmanharris", n)
    D = np.fft.rfft((out - dry) * w, axis=-1)
    X = np.fft.rfft(dry * w, axis=-1)
    f = np.fft.rfftfreq(n, 1 / sr)
    m = f < fc - 1000
    ed = np.sum(np.abs(D[:, m]) ** 2)
    ex = np.sum(np.abs(X[:, m]) ** 2)
    # also time domain: low-passed diff peak (dBFS)
    lp = post.zero_phase_fir((out - dry).astype(np.float64),
                             -post.highpass_taps(fc - 1000, sr) + _delta(post.highpass_taps(fc - 1000, sr)))
    return {"rel_db": round(10 * np.log10(ed / ex + 1e-300), 1),
            "lowband_diff_peak_dbfs": round(20 * np.log10(np.max(np.abs(lp)) + 1e-30), 1),
            "full_diff_peak_dbfs": round(20 * np.log10(np.max(np.abs(out - dry)) + 1e-30), 1)}


def _delta(h):
    d = np.zeros_like(h)
    d[len(h) // 2] = 1
    return d


def peak_rss_mb():
    class PMC(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]
    c = PMC()
    c.cb = ctypes.sizeof(c)
    fn = ctypes.windll.kernel32.K32GetProcessMemoryInfo
    fn.argtypes = [ctypes.c_void_p, ctypes.POINTER(PMC), ctypes.c_ulong]
    fn(ctypes.c_void_p(-1), ctypes.byref(c), c.cb)  # -1 = current-process pseudo handle
    return round(c.PeakWorkingSetSize / 2 ** 20, 1)


def main():
    cfg = pipeline.load_config("lew" if pipeline.SOURCE else "apollo")
    ref, sr_ref = audio_io.decode(REF)
    runner = ApolloRunner(pipeline.ensure_model(cfg), cfg["model"], "auto")
    R["load_info"] = {k: runner.load_info[k] for k in ("weights_only", "allowlisted", "missing", "unexpected", "n_keys")}
    d = detect.detect_cutoff(ref, sr_ref)
    R["detect_fullband"] = {"detected": d["detected"], "highest_hz": d["highest_hz"]}
    params = dict(pipeline.DEFAULTS)
    for name, path in FILES.items():
        r = R[name] = {}
        dry, sr = audio_io.decode(path)
        det = detect.detect_cutoff(dry, sr)
        tc = true_cliff(ref, sr_ref, dry, sr)
        r["detect"] = {"cutoff_hz": round(det["cutoff_hz"], 1), "true_cliff_hz": round(tc, 1),
                       "error_hz": round(abs(det["cutoff_hz"] - tc), 1),
                       "confidence": round(det["confidence"], 2), "drop_db": round(det["drop_db"], 1)}
        fc, _ = pipeline.resolve_crossover(params, det, sr)
        t0 = time.time()
        y44, meta = pipeline.ai_stage(dry, sr, runner, params["chunk_s"], params["overlap_s"])
        ai_s = time.time() - t0
        t1 = time.time()
        out, res = pipeline.mix_stage(dry, sr, y44, params, fc, return_residual=True)
        mix_s = time.time() - t1
        dur = dry.shape[1] / sr
        np.save(os.path.join(OUT, f"{name}_y44.npy"), y44)
        audio_io.write(os.path.join(OUT, f"{name}_restored.wav"), out, sr, "wav32f")
        r["sr"] = sr
        r["crossover_hz"] = round(fc, 1)
        r["null_test"] = null_test(out, dry, sr, fc)
        r["bands"] = []
        for lo in range(16000, 20000, 1000):
            b = {"band": f"{lo // 1000}-{lo // 1000 + 1}k", "ref": round(band_db(ref, sr_ref, lo, lo + 1000), 1),
                 "dry": round(band_db(dry, sr, lo, lo + 1000), 1), "out": round(band_db(out, sr, lo, lo + 1000), 1)}
            b["closer"] = abs(b["out"] - b["ref"]) < abs(b["dry"] - b["ref"])
            r["bands"].append(b)
        r["align"] = {"in_len": dry.shape[1], "out_len": out.shape[1], "delay_samples": meta["delay_samples"],
                      "delay_corr": meta["delay_corr"]}
        r["speed"] = {"duration_s": dur, "ai_s": round(ai_s, 2), "mix_s": round(mix_s, 2),
                      "realtime_x_ai": round(dur / ai_s, 2), "chunk_s": meta["chunk_s"],
                      "overlap_s": meta["overlap_s"], "gpu_peak_mb": meta["gpu_peak_mb"], "device": meta["device"]}
        # chunk-boundary jumps (boundaries are in 44.1k samples)
        b44 = meta["boundaries"]
        ov = int(meta["overlap_s"] * MODEL_SR)
        for sig, key in ((out, "out"), (res, "residual")):
            dd = np.max(np.abs(np.diff(sig, axis=1)), axis=0)
            near = np.zeros(len(dd), bool)
            for b in b44:
                s = int(b * sr / MODEL_SR)
                near[max(0, s - 1024):s + int(ov * sr / MODEL_SR) + 1024] = True
            r.setdefault("boundary_jump", {})[key] = {
                "max_near_boundaries": float(f"{dd[near].max():.6g}") if near.any() else None,
                "max_elsewhere": float(f"{dd[~near].max():.6g}"), "n_boundaries": len(b44)}
        # d=0 STFT round-trip of De-harsh
        h = res[:, :sr * 5].astype(np.float32)
        rt = post.deharsh(h, sr, fc, 0.0, force_stft=True)
        r["deharsh_d0_roundtrip_db"] = round(10 * np.log10(np.sum((rt - h) ** 2) / np.sum(h ** 2) + 1e-300), 1)

    # 5: OLA vs one-shot on a 12 s segment (CPU for both to isolate OLA effect)
    dry, sr = audio_io.decode(FILES["aac"])
    seg = dry[:, sr * 9:sr * 21]
    cpu = ApolloRunner(pipeline.ensure_model(cfg), cfg["model"], "cpu")
    x44 = pipeline.to_model_sr(seg, sr)
    t0 = time.time()
    y_ola, info = cpu.process(x44, 5.0, 1.0)
    y_one, _ = cpu.process(x44, 60.0, 1.0)  # one chunk covers all
    det = detect.detect_cutoff(dry, sr)
    fc, _ = pipeline.resolve_crossover(params, det, sr)
    taps = post.highpass_taps(fc, MODEL_SR)
    h_ola = post.zero_phase_fir(y_ola - x44, taps)
    h_one = post.zero_phase_fir(y_one - x44, taps)
    R["ola_vs_oneshot"] = {"segment_s": 12, "chunk_s": 5, "overlap_s": 1, "boundaries": info["boundaries"],
                           "hf_residual_diff_db": round(10 * np.log10(np.sum((h_ola - h_one) ** 2) / np.sum(h_one ** 2)), 1),
                           "cpu_seconds": round(time.time() - t0, 1)}
    R["peak_rss_mb"] = peak_rss_mb()

    # 11: cache — first render (AI + cache), second render (mix only), compare
    pipeline.clear_cache(FILES["aac"])
    factory = lambda: runner  # noqa: E731
    o1 = os.path.join(OUT, "aac_render1.wav")
    o2 = os.path.join(OUT, "aac_render2.wav")
    s1 = pipeline.render_file(FILES["aac"], o1, dict(params, format="wav32f"), factory, cfg)
    s2 = pipeline.render_file(FILES["aac"], o2, dict(params, format="wav32f"), factory, cfg)
    a1, _ = audio_io.decode(o1)
    a2, _ = audio_io.decode(o2)
    dd = a2 - a1
    R["cache"] = {"first_total_s": s1["total_seconds"], "first_cached": s1["cached"],
                  "second_total_s": s2["total_seconds"], "second_cached": s2["cached"],
                  "max_abs_diff_dbfs": round(20 * np.log10(np.max(np.abs(dd)) + 1e-30), 1),
                  "diff_rel_db": round(10 * np.log10(np.sum(dd ** 2) / np.sum(a1 ** 2) + 1e-300), 1)}
    with open(os.path.join(OUT, "acceptance.json"), "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1, default=float)
    print(json.dumps(R, ensure_ascii=False, indent=1, default=float))


if __name__ == "__main__":
    main()
