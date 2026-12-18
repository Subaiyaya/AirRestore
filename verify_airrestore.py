"""Offline, deterministic before/after checks. No model or torch required."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.fft import rfft, irfft
from airrestore.audio_io import decode, true_peak
from airrestore.detect import detect_cutoff


def db(power):
    return float(10 * np.log10(max(float(power), 1e-24)))


def seam_metrics(f, power, cut):
    """Local dips and bumps relative to the restored shoulder, no reference needed."""
    def level(a, b):
        return db(power[(f >= cut+a) & (f < cut+b)].mean())

    anchor = level(200, 600)
    cells = [level(a, a+25)-anchor for a in range(0, 400, 25)]
    return dict(seam_25_75_db=level(25,75)-anchor, seam_min_db=min(cells),
                seam_max_db=max(cells), seam_width_hz=25*sum(d < -9 for d in cells),
                seam_bump_width_hz=25*sum(d > 9 for d in cells),
                seam_cells_db=cells)


def check(x, y, sr, cutoff=None, gain_db=0., fullband=False):
    if x.shape != y.shape or not x.size or not np.isfinite(x).all() or not np.isfinite(y).all():
        raise ValueError("聲道、長度不符或含空白／非有限資料")
    detected = detect_cutoff(x, sr)["cutoff_hz"]
    cut = None if fullband else (cutoff or detected)
    if cut is not None and not 1000 < cut < min(sr, 44100)/2:
        raise ValueError("截斷頻率超出分析範圍")
    peak = true_peak(y)
    result = dict(sr=sr, samples=x.shape[1], detected_hz=detected, cutoff_hz=cut,
                  gain_db=gain_db, dbtp=db(peak**2), sample_peak_db=db(float(np.max(np.abs(y)))**2))
    fail = []
    if peak > 1:
        fail.append("真峰值超標")
    if fullband and detected:
        fail.append("全頻誤判")
    if cutoff and (not detected or abs(cutoff-detected) > 250):
        result["detection_warning"] = "自動偵測與指定值不符"
    # Hann blocks with 50% overlap. Sum channel cross-spectra, never
    # downmix before lag measurement (anti-phase stereo is valid).
    n = max(16384, 1 << int(np.ceil(np.log2(sr / 5))))
    f = np.fft.rfftfreq(n, 1/sr)
    win = np.hanning(n)
    dry, wet, raw, err, mid, side = np.zeros((6,len(f)))
    cross = np.zeros(len(f), complex)
    interior = np.zeros(len(f))
    if not np.isfinite(gain_db) or not -200 <= gain_db <= 0:
        raise ValueError("無效的輸出增益")
    gain = 10**(gain_db/20)
    diff = 0.
    for i in range(-n//2, x.shape[1], n//2):
        def frame(z):
            v = z[:, max(0,i):i+n]
            left = max(0,-i)
            return rfft(v * win[left:left+v.shape[1]], n)
        a, b = frame(x), frame(y)
        diff = max(diff, float(np.max(np.abs(x[:,max(0,i):i+n]-y[:,max(0,i):i+n]))))
        dry += (abs(a)**2).mean(0)
        power = (abs(b/gain)**2).mean(0)
        wet += power
        # Zero-padding the first/last partial frame can mask a deep notch
        # on quiet material. Use complete windows for narrow-band checks.
        if 0 <= i and i+n <= x.shape[1]:
            interior += power
        raw += (abs(a-b)**2).mean(0)
        err += (abs(a-b/gain)**2).mean(0)
        cross += (a.conj()*b).sum(0)
        if len(x)==2:
            mid += np.where(f< (cut or sr/2), abs(a[0]+a[1])**2,abs(b[0]+b[1])**2)
            side += np.where(f< (cut or sr/2), abs(a[0]-a[1])**2,abs(b[0]-b[1])**2)
    low = f < (cut or sr/2+1)
    def error(p, mask):
        if not p[mask].any():
            return -240.
        return db(p[mask].sum()) - db(dry[mask].sum()) if dry[mask].sum() else (-240 if not p[mask].sum() else 240)
    cc = irfft(cross * low)
    lag = int(np.argmax(cc))
    if lag > n//2:
        lag -= n
    result.update(lag_samples=lag, max_abs_diff=diff, low_raw_db=error(raw,low),
                  low_null_db=error(err,low), low_guard_100hz_db=error(err,f<(cut or sr/2)-100))
    if lag:
        fail.append("對位偏移")
    if cut is None:
        if diff > 1.25e-7:
            fail.append("未截斷卻改音")
    else:
        if result["low_null_db"] > -85:
            fail.append("低頻誤差")
        top = min(sr/2,22050)-150
        pre = (f>=cut-1250)&(f<cut-250)
        high = (f>=cut+200)&(f<top)
        if high.sum()<100 or dry[pre].sum()<1e-16:
            fail.append("有效頻帶不足")
        else:
            def sm(mask):
                return db(side[mask].sum())-db(mid[mask].sum())
            ref = db(dry[pre].mean())
            edges = np.linspace(cut+200,top,max(4,1+round((top-cut-200)/500)))
            bands = []
            for l,h in zip(edges,edges[1:]):
                mask = (f>=l)&(f<h)
                bands.append([round((l+h)/2),db(wet[mask].mean())-ref])
            slope = float(np.polyfit(np.log2(np.array(bands)[:,0]),np.array(bands)[:,1],1)[0])
            level = db(wet[high].mean())-ref
            result.update(high_vs_pre_db=level, slope_db_oct=slope, bands_hz_relative_db=bands,
                          high_change_db=db(wet[high].mean())-db(dry[high].mean()))
            local = interior if x.shape[1] >= n else wet
            result.update(seam_metrics(f, local, cut))
            if result["seam_25_75_db"] < -12 or result["seam_width_hz"] >= 75:
                fail.append("過渡區凹陷")
            if result["seam_bump_width_hz"] > 0:
                fail.append("過渡區凸起")
            def band_level(i):
                return db(local[(f >= edges[i-1]) & (f < edges[i])].mean())
            tail = band_level(-1) - band_level(-3)
            result["top_delta_db"] = tail
            result["top_warning"] = abs(tail) > 6 or bands[-1][1] > 3
            if not -22 <= level <= 5 or max(b[1] for b in bands)>8 or result["high_change_db"] < 1:
                fail.append("高頻缺失或過亮")
            if abs(slope) > 60 and abs(bands[-1][1]-bands[0][1]) > 9:
                fail.append("高頻斜率異常")
            if len(x)==2 and side[pre].sum()+side[high].sum()>1e-12:
                result.update(sm_pre_db=sm(pre), sm_high_db=sm(high), sm_delta_db=sm(high)-sm(pre))
                if abs(result["sm_delta_db"])>9:
                    fail.append("立體聲寬度不連續")
    return dict(result, passed=not fail, failures=fail)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("before")
    ap.add_argument("after")
    group=ap.add_mutually_exclusive_group()
    group.add_argument("--cutoff",type=float)
    group.add_argument("--fullband",action="store_true")
    ap.add_argument("--stats",help="讀取匯出 JSON 的 gain_db")
    ap.add_argument("--json-out")
    ap.add_argument("--markdown")
    args=ap.parse_args()
    x,s=decode(args.before)
    y,t=decode(args.after)
    if s!=t:
        ap.error("取樣率不符")
    gain=json.loads(Path(args.stats).read_text(encoding="utf8")).get("gain_db",0.) if args.stats else 0.
    data=check(x,y,s,args.cutoff,gain,args.fullband)
    out=json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    print(out)
    if args.json_out:
        Path(args.json_out).write_text(out,encoding="utf8")
    if args.markdown:
        Path(args.markdown).write_text("# AirRestore 健檢\n\n"+"\n".join(
            f"- {k}　{v}" for k,v in data.items()),encoding="utf8")
    return 0 if data["passed"] else 1


if __name__=="__main__":
    raise SystemExit(main())
