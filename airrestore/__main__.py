"""Command line: python -m airrestore in.m4a out.wav --amount 1 --deharsh 0.3

Extra modes (used by VocalTuneAgent):
  --detect-only                     only run the cutoff detection, print JSON (output may be "-");
                                    with --export-model-input X also write the 44.1 kHz AI input
  --model-out apollo.flac [--model-out-meta meta.json | --model-out-gain G]
                                    import an Apollo output computed elsewhere into the cache
                                    (validated: 44.1 kHz, channels, length, alignment), then render
  --json-out stats.json             also write the printed JSON to a file
"""
import argparse
import json
import os
import sys

from . import pipeline


def _write_json(path, data):
    if path:
        d = os.path.dirname(os.path.abspath(path))
        os.makedirs(d, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1, default=float)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="airrestore", description="AirRestore 高頻修復（命令列）")
    ap.add_argument("--model", choices=["overtone", "apollo", "lew"], default="overtone",
                    help="Overtone (default), Apollo or Lew Universal (non-commercial only)")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--amount", type=float, default=1.0, help="0~1.5，預設 1")
    ap.add_argument("--deharsh", type=float, default=0.3, help="0~1，預設 0.3")
    ap.add_argument("--crossover", type=float, default=None,
                    help="手動分頻點 Hz（省略=自動：截斷頻率 + 20 Hz，未偵測到則保留原音）")
    ap.add_argument("--cutoff", type=float, default=None,
                    help="已知的截斷頻率 Hz：跳過偵測，自動分頻點與自動補足高頻音量都用它（例如 UVR 分出的伴奏，"
                         "截斷上面被模型填了一層雜訊而偵測不到時，改用原曲偵測到的截斷）")
    ap.add_argument("--no-airmatch", action="store_true",
                    help="關閉「自動補足高頻音量」（預設開：補回的高頻接上截斷前的頻譜走勢）")
    ap.add_argument("--format", default="wav24", choices=["wav24", "wav32f", "flac24", "mp3"])
    ap.add_argument("--chunk", type=float, default=None)
    ap.add_argument("--overlap", type=float, default=None)
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--detect-only", action="store_true", help="只做截斷偵測，輸出 JSON")
    ap.add_argument("--model-out", default=None, help="匯入外部算好的 Apollo 輸出（44.1 kHz）到快取再混合")
    ap.add_argument("--model-out-meta", default=None, help="外部輸出的 meta.json（含 store_gain）")
    ap.add_argument("--model-out-gain", type=float, default=None, help="外部輸出的 store_gain（預設 1）")
    ap.add_argument("--json-out", default=None, help="把結果 JSON 另存成檔案")
    ap.add_argument("--export-model-input", default=None,
                    help="與 --detect-only 併用：偵測到截斷時，另存 AI 要吃的 44.1 kHz 輸入（.flac 或 .wav）")
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    a = ap.parse_args(argv)
    paths = [os.path.normcase(os.path.realpath(x)) for x in
             (a.input, None if a.detect_only else a.output, a.json_out) if x]
    if len(paths) != len(set(paths)):
        ap.error("輸入、輸出與報告必須使用不同路徑")
    cfg = pipeline.load_config(a.model)

    if a.detect_only:
        from . import audio_io, detect
        dry, sr = audio_io.decode(a.input, cfg.get("ffmpeg", "ffmpeg"))
        det = detect.detect_cutoff(dry, sr)
        res = {"input": os.path.abspath(a.input), "sr": sr, "channels": int(dry.shape[0]),
               "duration_s": round(dry.shape[1] / sr, 3), "detected": bool(det["detected"]),
               "cutoff_hz": det["cutoff_hz"], "drop_db": round(float(det["drop_db"]), 1),
               "confidence": round(float(det["confidence"]), 3), "highest_hz": det.get("highest_hz"),
               "crossover_auto_hz": detect.auto_crossover(det["cutoff_hz"]) if det["detected"] else None,
               "peak_dbfs": round(audio_io.peak_dbfs(dry), 2)}
        if a.export_model_input and det["detected"]:
            # the exact 44.1 kHz signal the AI stage would see (same rule as colab_fill_cache:
            # FLAC 24-bit when it cannot clip, else float WAV); extension is chosen here
            import numpy as np
            import soundfile as sf
            x44 = pipeline.to_model_sr(dry, sr)
            base = os.path.splitext(a.export_model_input)[0]
            if float(np.max(np.abs(x44))) < 0.999:
                p, kw = base + ".flac", {"format": "FLAC", "subtype": "PCM_24"}
            else:
                p, kw = base + ".wav", {"format": "WAV", "subtype": "FLOAT"}
            os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
            sf.write(p, np.ascontiguousarray(x44.T), pipeline.MODEL_SR, **kw)
            res["model_input"] = os.path.abspath(p)
        _write_json(a.json_out, res)
        print(json.dumps(res, ensure_ascii=False, indent=1, default=float))
        return 0

    params = {"amount": a.amount, "deharsh": a.deharsh, "format": a.format, "airmatch": not a.no_airmatch,
              "chunk_s": a.chunk or cfg.get("chunk_seconds", 10.0),
              "overlap_s": a.overlap or cfg.get("overlap_seconds", 2.0)}
    if a.crossover:
        params.update(cutoff_mode="manual", crossover_hz=a.crossover)
    if a.cutoff:
        if not (1000.0 <= a.cutoff <= 48000.0):
            ap.error("--cutoff 需介於 1000 與 48000 Hz")
        params["cutoff_hz"] = float(a.cutoff)
    holder = {}

    def factory():
        if a.model_out:  # an imported model_out must never silently turn into a local AI run
            raise RuntimeError("model_out was imported but the cache lookup missed")
        if "r" not in holder:
            holder["r"] = pipeline.make_runner(cfg)
        return holder["r"]

    def prog(stage, frac, el):
        sys.stderr.write(f"\r{stage} {frac * 100:5.1f}%  {el:6.1f}s")
        sys.stderr.flush()

    imported = None
    if a.model_out:
        src_meta = {}
        if a.model_out_meta:
            with open(a.model_out_meta, encoding="utf-8") as f:
                src_meta = json.load(f)
        gain = a.model_out_gain if a.model_out_gain is not None else float(src_meta.get("store_gain", 1.0))
        imported = pipeline.import_model_out(a.input, a.model_out, cfg, store_gain=gain, src_meta=src_meta)
    st = pipeline.render_file(a.input, a.output, params, factory, cfg, prog,
                              use_cache=(not a.no_cache) or bool(a.model_out))
    sys.stderr.write("\n")
    if imported is not None:
        st["imported"] = {k: imported.get(k) for k in ("import_check", "backend", "imported_from")}
    _write_json(a.json_out, st)
    print(json.dumps(st, ensure_ascii=False, indent=1, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
