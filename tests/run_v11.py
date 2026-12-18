"""v1.1 acceptance (crossover = cutoff - 0.5 kHz, Auto Air Level). Uses the AI cache only,
except the synthetic tilted reference (item 2) which is run once on the local GPU and cached.

Run: .venv\\Scripts\\python.exe tests\\run_v11.py   -> tests/out/v11_acceptance.json
"""
import json
import os
import subprocess
import sys
import time

import numpy as np
import soundfile as sf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from airrestore import audio_io, detect, pipeline, post  # noqa: E402
from airrestore.infer import MODEL_SR  # noqa: E402
from run_acceptance import band_db, null_test  # noqa: E402
import make_test_audio  # noqa: E402

T = os.path.join(ROOT, "tests")
OUT = os.path.join(T, "out")
REF = os.path.join(T, "ref_fullband.wav")
FILES = {"aac": os.path.join(T, "ref_aac128.m4a"), "opus": os.path.join(T, "ref_opus128.opus")}
TILT_REF = os.path.join(T, "ref_tilt_fullband.wav")
TILT_AAC = os.path.join(T, "ref_tilt_aac128.m4a")
R = {}


def v1_mix_stage(dry, sr, y44, params, crossover_hz):
    """Verbatim v1.0 mix stage (reference for item 5)."""
    n = dry.shape[1]
    x44 = pipeline.to_model_sr(dry, sr)
    m = min(x44.shape[1], y44.shape[1])
    r = np.zeros_like(x44)
    r[:, :m] = y44[:, :m] - x44[:, :m]
    h = post.zero_phase_fir(r, post.highpass_taps(crossover_hz, MODEL_SR))
    h = post.deharsh(h, MODEL_SR, crossover_hz, float(params.get("deharsh", 0.3)))
    h_nat = pipeline.resample(h, MODEL_SR, sr, n)
    return (dry + float(params.get("amount", 1.0)) * h_nat).astype(np.float32)


def bands(ref, sr_ref, dry, sr, out, lo=16000, hi=20000):
    rows = []
    for a in range(lo, hi, 1000):
        b = {"band": f"{a // 1000}-{a // 1000 + 1}k", "ref": round(band_db(ref, sr_ref, a, a + 1000), 2),
             "dry": round(band_db(dry, sr, a, a + 1000), 2), "out": round(band_db(out, sr, a, a + 1000), 2)}
        b["out_minus_ref"] = round(b["out"] - b["ref"], 2)
        b["dry_minus_ref"] = round(b["dry"] - b["ref"], 2)
        dry_ok = abs(b["dry_minus_ref"]) <= 2.0
        b["dry_already_ok"] = dry_ok
        # brief: |out-ref| <= 2 dB and not worse than dry; "dry already accurate" bands (|dry-ref| <= 2):
        # |out-dry| <= 0.5 dB is the tolerance. strict_not_worse also demands |out-ref| <= |dry-ref|.
        b["out_minus_dry"] = round(b["out"] - b["dry"], 2)
        b["pass"] = bool(abs(b["out_minus_ref"]) <= 2.0 and (
            abs(b["out_minus_dry"]) <= 0.5 if dry_ok else abs(b["out_minus_ref"]) <= abs(b["dry_minus_ref"])))
        b["strict_not_worse"] = bool(abs(b["out_minus_ref"]) <= abs(b["dry_minus_ref"]) + 1e-9)
        rows.append(b)
    return rows


def make_tilt():
    """Synthetic reference whose HF falls naturally: -6 dB/oct above 10 kHz."""
    x = make_test_audio.make(seed=7).astype(np.float64)
    n = x.shape[1]
    X = np.fft.rfft(x, axis=-1)
    f = np.fft.rfftfreq(n, 1 / make_test_audio.SR)
    X *= np.where(f > 10000, 10000 / np.maximum(f, 1), 1.0)
    y = np.fft.irfft(X, n, axis=-1)
    y *= 0.89 / np.max(np.abs(y))
    sf.write(TILT_REF, y.T.astype(np.float32), make_test_audio.SR, subtype="PCM_24")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", TILT_REF, "-c:a", "aac", "-b:a", "128k", TILT_AAC],
                   check=True)


def main():
    cfg = pipeline.load_config("lew" if pipeline.SOURCE else "apollo")
    ref, sr_ref = audio_io.decode(REF)
    d = detect.detect_cutoff(ref, sr_ref)
    R["4_fullband"] = {"detected": d["detected"], "highest_hz": d["highest_hz"],
                       "crossover": pipeline.resolve_crossover(pipeline.DEFAULTS, d, sr_ref)}
    params = dict(pipeline.DEFAULTS)
    no_runner = lambda: (_ for _ in ()).throw(RuntimeError("no AI allowed here"))  # noqa: E731
    for name, path in FILES.items():
        r = R[name] = {}
        dry, sr = audio_io.decode(path)
        det = detect.detect_cutoff(dry, sr)
        fc, note = pipeline.resolve_crossover(params, det, sr)
        c = pipeline.load_cache(path, cfg["model_path"])
        assert c is not None, f"no cache for {path}"
        y44, meta = c
        r.update(sr=sr, cutoff_hz=round(det["cutoff_hz"], 1), crossover_hz=round(fc, 1), cache_backend=meta.get("backend"))
        air = pipeline.air_curve_full(path, dry, sr, y44, fc, det["cutoff_hz"])
        mi = {}
        out = pipeline.mix_stage(dry, sr, y44, params, fc, cutoff_hz=det["cutoff_hz"], air=air, info=mi)
        r["airmatch"] = mi["air"]
        r["bands_new"] = bands(ref, sr_ref, dry, sr, out)
        out_off = pipeline.mix_stage(dry, sr, y44, dict(params, airmatch=False), fc, cutoff_hz=det["cutoff_hz"])
        r["bands_airmatch_off"] = bands(ref, sr_ref, dry, sr, out_off)
        out_dh0 = pipeline.mix_stage(dry, sr, y44, dict(params, deharsh=0.0), fc, cutoff_hz=det["cutoff_hz"], air=air)
        r["bands_deharsh0"] = bands(ref, sr_ref, dry, sr, out_dh0)
        out_v10 = v1_mix_stage(dry, sr, y44, params, max(10000.0, det["cutoff_hz"] - 2000.0))  # v1.0 as shipped
        r["bands_v10_same_cache"] = bands(ref, sr_ref, dry, sr, out_v10)
        r["null_test"] = null_test(out, dry, sr, fc)
        r["null_test_airmatch_off"] = null_test(out_off, dry, sr, fc)
        r["len"] = {"in": dry.shape[1], "out": out.shape[1]}
        # 5: airmatch off == v1 algorithm with the same crossover / Amount / De-harsh
        for p in (params, dict(params, amount=0.7, deharsh=0.6)):
            v1 = v1_mix_stage(dry, sr, y44, p, fc)
            nw = pipeline.mix_stage(dry, sr, y44, dict(p, airmatch=False), fc, cutoff_hz=det["cutoff_hz"])
            r.setdefault("off_equals_v1", []).append(
                {"amount": p["amount"], "deharsh": p["deharsh"], "bit_identical": bool(np.array_equal(v1, nw)),
                 "max_abs_diff": float(np.max(np.abs(v1 - nw)))})
        audio_io.write(os.path.join(OUT, f"v11_{name}_out.wav"), out, sr, "wav32f")
        # 5: cached re-render timing (fresh process memo state is warm after air_curve_full; time both)
        pipeline._air_memo.clear()
        tim = {}
        for tag, pp in (("airmatch_on_cold", params), ("airmatch_on_warm", params),
                        ("airmatch_off", dict(params, airmatch=False)),
                        ("amount120_dh50", dict(params, amount=1.2, deharsh=0.5))):
            st = pipeline.render_file(path, os.path.join(OUT, f"v11_{name}_render_{tag}.wav"),
                                      dict(pp, format="wav32f"), no_runner, cfg)
            tim[tag] = {"total_s": st["total_seconds"], "cached": st["cached"],
                        "airmatch_text": (st["airmatch"] or {}).get("text")}
        r["rerender"] = tim
        a1, _ = audio_io.decode(os.path.join(OUT, f"v11_{name}_render_airmatch_on_cold.wav"))
        r["render_vs_mix_max_abs_diff"] = float(np.max(np.abs(a1 - out)))

    # 2: no over-boost on a naturally falling HF reference
    if not os.path.isfile(TILT_AAC):
        make_tilt()
    tref, tsr_ref = audio_io.decode(TILT_REF)
    dry, sr = audio_io.decode(TILT_AAC)
    det = detect.detect_cutoff(dry, sr)
    fc, _ = pipeline.resolve_crossover(params, det, sr)
    holder = {}

    def factory():
        if "r" not in holder:
            from airrestore.infer import ApolloRunner
            holder["r"] = ApolloRunner(pipeline.ensure_model(cfg), cfg["model"], "auto")
        return holder["r"]

    y44, meta = pipeline.get_model_out(TILT_AAC, dry, sr, factory, cfg, params)
    air = pipeline.air_curve_full(TILT_AAC, dry, sr, y44, fc, det["cutoff_hz"])
    mi = {}
    out = pipeline.mix_stage(dry, sr, y44, params, fc, cutoff_hz=det["cutoff_hz"], air=air, info=mi)
    out_off = pipeline.mix_stage(dry, sr, y44, dict(params, airmatch=False), fc, cutoff_hz=det["cutoff_hz"])
    rows = []
    for a in list(range(int(np.floor(det["cutoff_hz"] / 1000) * 1000), 22000, 1000)):
        b = min(a + 1000, 22000)
        rr = {"band": f"{a / 1000:g}-{b / 1000:g}k", "ref": round(band_db(tref, tsr_ref, a, b), 2),
              "dry": round(band_db(dry, sr, a, b), 2), "out": round(band_db(out, sr, a, b), 2),
              "out_airmatch_off": round(band_db(out_off, sr, a, b), 2)}
        rr["out_minus_ref"] = round(rr["out"] - rr["ref"], 2)
        rr["pass_not_over_2db"] = rr["out_minus_ref"] <= 2.0
        rows.append(rr)
    R["2_tilt"] = {"cutoff_hz": round(det["cutoff_hz"], 1), "crossover_hz": round(fc, 1),
                   "ai_cached": meta.get("cached"), "ai_device": meta.get("device"),
                   "airmatch": mi["air"], "bands": rows,
                   "null_test": null_test(out, dry, sr, fc)}
    audio_io.write(os.path.join(OUT, "v11_tilt_out.wav"), out, sr, "wav32f")
    with open(os.path.join(OUT, "v11_acceptance.json"), "w", encoding="utf-8") as f:
        json.dump(R, f, ensure_ascii=False, indent=1, default=float)
    print(json.dumps(R, ensure_ascii=False, indent=1, default=float))


if __name__ == "__main__":
    main()
