"""Post-processing on the AI residual: linear-phase high-pass, Auto Air Level and De-harsh."""
import numpy as np
import scipy.fft
from numpy.lib.stride_tricks import sliding_window_view
from scipy.ndimage import uniform_filter
from scipy.signal import firwin, firwin2, kaiserord, oaconvolve

from .detect import long_term_spectrum, smooth

AIR_SLOPE_RANGE = (-12.0, 0.0)   # dB/oct allowed for the extrapolated trend (never tilts up)
AIR_GAIN_RANGE = (-6.0, 13.5)    # extra headroom near the model bandwidth limit
AIR_RAMP_HZ = 30.0
AIR_BAND_HZ = 500.0
AIR_TAPS = 4095                  # ~11 Hz resolution at 44.1 kHz


def air_match(x, h, sr, cutoff_hz, top_hz=None, nfft=8192):
    """Auto Air Level: one fixed (whole-track) EQ for the high-passed residual h.

    x: dry at sr (model rate), h: high-passed residual (Amount 100 %, De-harsh 0).
    1) long-term mean-power spectrum of the dry (non-silent frames); linear fit of dB vs
       log2(f) over [max(4k, cutoff-6k), cutoff-0.5k] -> slope clamped to -12..0 dB/oct;
    2) target above the cutoff = that line extrapolated;
    3) gain per 500 Hz band = target - measured(x + h), smoothed over neighbouring bands,
       bounded by a frequency-dependent ceiling, ramped above the cutoff;
    4) linear-phase FIR (firwin2). Returns dict(taps, slope_db_oct, bands, summary, ...).
    """
    top = float(min(sr / 2, top_hz or sr / 2))
    f, D = long_term_spectrum(x, sr, nfft, stat="mean")
    _, O = long_term_spectrum(x, sr, nfft, stat="mean", add=h)
    df = f[1] - f[0]
    Ds = smooth(D, round(200 / df))
    lo, hi = max(4000.0, cutoff_hz - 6000.0), cutoff_hz - 500.0
    fl = np.geomspace(lo, hi, 96)  # log-spaced so every octave weighs the same
    yl = np.interp(fl, f, Ds)
    slope_raw = float(np.polyfit(np.log2(fl), yl, 1)[0])
    slope = float(np.clip(slope_raw, *AIR_SLOPE_RANGE))
    icpt = float(np.mean(yl - slope * np.log2(fl)))
    # Limit extrapolation from a loud lower octave on dark material.
    anchor = (f >= hi - 1000) & (f <= hi)
    residual = Ds[anchor] - (icpt + slope * np.log2(f[anchor]))
    if residual.size:
        icpt += min(0., float(np.median(residual)) + 1.5)
    target_bin = icpt + slope * np.log2(np.maximum(f, 1.0))

    edges = np.arange(cutoff_hz, top, AIR_BAND_HZ)
    edges = np.append(edges, top) if top - edges[-1] >= AIR_BAND_HZ / 2 else np.append(edges[:-1], top)
    cen, g, tgt, act = [], [], [], []
    for a, b in zip(edges[:-1], edges[1:]):
        m = (f >= a) & (f < b)
        if not m.any():
            continue
        t_db = 10 * np.log10(np.mean(10 ** (target_bin[m] / 10)))
        o_db = 10 * np.log10(np.mean(10 ** (O[m] / 10)))
        cen.append(0.5 * (a + b)), tgt.append(t_db), act.append(o_db), g.append(t_db - o_db)
    cen, g = np.array(cen), np.array(g)
    # The final bins collapse faster than a three-band average can track.
    # Follow the measured deficit there, but never boost an empty band.
    top_weight = np.clip((cen - 20200) / 1500, 0., 1.)
    if len(g) >= 3:
        avg = np.convolve(np.pad(g, 1, mode="edge"), np.ones(3) / 3, mode="valid")
        g = avg + top_weight * (g - avg)
    # Reserve the extra top octave correction for a short missing tail
    # with a shallow incoming slope. Wider extrapolations are uncertain.
    confidence = np.clip(1 - (top-cutoff_hz-2000)/2000, 0., 1.)
    confidence *= np.clip((slope_raw+14)/8, 0., 1.)
    ceiling = AIR_GAIN_RANGE[1] + 6 * top_weight * confidence
    g += 1.45 * confidence * np.clip((cen-19600)/650, 0., 1.)
    # Keep the correction conservative on steeply darkening material.
    g -= 1.6 * np.clip((-slope_raw-12)/8, 0., 1.)
    deficit = np.array(tgt) - np.array(act)
    ceiling *= np.clip((45-deficit)/15, 0., 1.)
    g = np.clip(g, AIR_GAIN_RANGE[0], ceiling)

    grid = np.linspace(0, sr / 2, 4097)
    gd = np.interp(grid, cen, g) * np.clip((grid - cutoff_hz) / AIR_RAMP_HZ, 0.0, 1.0)
    taps = firwin2(AIR_TAPS, grid, 10 ** (gd / 20), fs=sr, window=("kaiser", 8.0))

    # 1 kHz summary bands (what the UI shows)
    summ = []
    s0 = cutoff_hz
    for b in list(np.arange(np.floor(cutoff_hz / 1000) * 1000 + 1000, min(top, 20000.0) + 1, 1000)) + [top]:
        if b - s0 < 200:
            continue
        m = (grid >= s0 + AIR_RAMP_HZ * (s0 == cutoff_hz)) & (grid < b)
        if m.any():
            summ.append({"lo": round(s0), "hi": round(b), "db": round(float(np.mean(gd[m])), 1)})
        s0 = b
        if b >= top:
            break
    text = "、".join(f"{s['lo'] / 1000:.1f}–{s['hi'] / 1000:.1f} kHz {s['db']:+.1f} dB" for s in summ)
    return {"taps": taps, "slope_db_oct": round(slope, 2), "slope_raw_db_oct": round(slope_raw, 2),
            "fit_hz": [round(lo), round(hi)], "cutoff_hz": float(cutoff_hz),
            "bands": [{"hz": round(float(c)), "target_db": round(float(t), 2), "actual_db": round(float(o), 2),
                       "gain_db": round(float(gg), 2)} for c, t, o, gg in zip(cen, tgt, act, g)],
            "summary": summ, "text": text}


def air_info(air):
    """JSON-safe part of an air_match result."""
    return None if air is None else {k: v for k, v in air.items() if k != "taps"}


def highpass_taps(fc, sr, width=1000.0, atten_db=120.0):
    """Kaiser-windowed linear-phase FIR high-pass (-6 dB at fc, transition fc +/- width/2)."""
    numtaps, beta = kaiserord(atten_db, width / (sr / 2))
    if numtaps % 2 == 0:
        numtaps += 1  # type I (odd) for high-pass
    return firwin(numtaps, fc, window=("kaiser", beta), pass_zero=False, fs=sr)


def zero_phase_fir(x, taps):
    """Apply a symmetric FIR and remove its group delay -> zero phase, same length."""
    d = (len(taps) - 1) // 2
    out = np.empty_like(x)
    block = 1 << 19
    kernel = taps.astype(x.dtype, copy=False)
    for start in range(0, x.shape[-1], block):
        stop = min(start + block, x.shape[-1])
        left = max(0, start - d)
        part = x[..., left:stop + d]
        y = oaconvolve(part, kernel[None, :] if x.ndim == 2 else kernel, mode="same", axes=-1)
        out[..., start:stop] = y[..., start-left:stop-left]
    return out


def _stft(x, nfft, hop, win):
    pad = nfft
    extra = (-(len(x) + 2 * pad - nfft)) % hop
    xp = np.pad(x, (pad, pad + extra))
    frames = sliding_window_view(xp, nfft)[::hop] * win
    return scipy.fft.rfft(frames, axis=-1, workers=2), len(xp)


def _ola(frames, hop, total, nfft):
    """Overlap-add frames (hop = nfft/k) without a Python loop over frames."""
    k = nfft // hop
    y = np.zeros(total + nfft, frames.dtype)
    for j in range(k):
        f = frames[j::k]
        if len(f) == 0:
            continue
        seg = f.reshape(-1)
        st = j * hop
        y[st:st + len(seg)] += seg
    return y[:total]


def _istft(X, nfft, hop, win, total):
    frames = scipy.fft.irfft(X, n=nfft, axis=-1, workers=2) * win
    y = _ola(frames, hop, total, nfft)
    w2 = _ola(np.broadcast_to(win * win, frames.shape).astype(frames.dtype), hop, total, nfft)
    return y / np.maximum(w2, 1e-8)


def deharsh(h, sr, fc, d, nfft=1024, force_stft=False, _split=True):
    """Soften the residual h[ch, n] above fc. d in 0..1. d=0 returns input (identity).

    a) tilt: -(6*d) dB/octave above fc, capped at -18 dB
    b) peak suppression: STFT magnitude above a ~50 ms / ~600 Hz smoothed envelope is
       compressed with ratio 1 + 2*d (max 3:1).
    """
    d = float(np.clip(d, 0.0, 1.0))
    if d <= 0.0 and not force_stft:
        return h
    hop = nfft // 4
    # Keep frame grid and enough context for smoothing + both Hann windows.
    block = hop * 1024
    if _split and h.shape[1] > block + 2 * nfft * 8:
        buf = np.empty_like(h)
        margin = hop * (8 + int(np.ceil(.05 * sr / hop)))
        for a in range(0, h.shape[1], block):
            b = min(a + block, h.shape[1])
            left = max(a - margin, 0)
            part = deharsh(h[:, left:b + margin], sr, fc, d, nfft, force_stft, _split=False)
            buf[:, a:b] = part[:, a-left:b-left]
        return buf
    win = np.hanning(nfft + 1)[:-1].astype(np.float32)  # periodic Hann
    freqs = np.arange(nfft // 2 + 1) * sr / nfft
    tilt = np.where(freqs > fc, -6.0 * d * np.log2(np.maximum(freqs, fc) / fc), 0.0)
    tilt = np.maximum(tilt, -18.0)
    tf = max(1, int(round(0.05 * sr / hop)))
    fb = max(1, int(round(600.0 / (sr / nfft))))
    ratio = 1.0 + 2.0 * d
    out = np.empty_like(h)
    n = h.shape[-1]
    for c in range(h.shape[0]):
        X, total = _stft(h[c].astype(np.float32), nfft, hop, win)
        if d > 0:
            # only bins above fc - 1 kHz are modified (residual is high-passed); the envelope
            # also starts there, with 'nearest' edge handling
            k0 = int(np.searchsorted(freqs, fc - 1000.0))
            Xu = X[:, k0:]
            P = (Xu.real ** 2 + Xu.imag ** 2).astype(np.float32)
            env = uniform_filter(P, size=(tf, fb), mode="nearest") + 1e-20
            over = np.maximum(10 * np.log10((P + 1e-20) / env), 0.0)
            gdb = -over * (1.0 - 1.0 / ratio) + tilt[None, k0:].astype(np.float32)
            Xu *= (10 ** (gdb / 20)).astype(np.float32)
        y = _istft(X, nfft, hop, win, total)
        out[c] = y[nfft:nfft + n]
    return out


def match_width(x, h, sr, cutoff):
    """Match residual S/M to nearby dry, with bounded, energy-neutral gains."""
    if x.shape[0] != 2 or x.shape[1] < 8192:
        return 0.
    n = 8192
    idx = np.linspace(0, (x.shape[1]-n)//n, min(96, x.shape[1]//n), dtype=int)
    f = np.fft.rfftfreq(n, 1/sr)
    win = np.hanning(n).astype(np.float32)

    def powers(z, lo, hi):
        mask = (f>=lo) & (f<hi)
        if not mask.any():
            return 0., 0.
        frames = sliding_window_view(z, n, axis=-1)[:, ::n, :][:, idx]
        l, r = scipy.fft.rfft(frames*win, workers=2)[:, :, mask]
        return tuple(float(np.mean(abs(c)**2)) for c in (l+r, l-r))

    m, s = powers(x, cutoff-1250, cutoff-250)
    a, b = powers(h, cutoff+200, min(sr/2, 22050)-150)
    if min(m,s,a,b) < 1e-12:
        return 0.
    delta = float(np.clip(10*np.log10(s*a/(m*b)), -4.5, 4.5))
    ratio = 10**(delta/20)
    scale = .5*np.sqrt((a+b)/(a+b*ratio**2))
    for i in range(0,h.shape[1],1<<18):
        l,r = h[:,i:i+(1<<18)]
        mid = (l+r)*float(scale)
        side = (l-r)*float(scale*ratio)
        l[:] = mid+side
        r[:] = mid-side
    return delta
