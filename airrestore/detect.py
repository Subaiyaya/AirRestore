"""Codec low-pass (cutoff) detection from the long-term spectrum."""
import numpy as np
import scipy.fft


def long_term_spectrum(x, sr, nfft=8192, max_frames=1500, stat="p90", add=None):
    """Per-bin dB over non-silent frames (channel powers averaged).

    stat="p90": 90th percentile of per-frame dB (cutoff detection, plots);
    stat="mean": dB of the long-term mean power (energy-faithful; used by Auto Air Level)."""
    if x.ndim == 1:
        x = x[None]
    hop = nfft // 2
    n = x.shape[1]
    if n < nfft:
        x = np.pad(x, ((0, 0), (0, nfft - n)))
        n = nfft
    nfr = 1 + (n - nfft) // hop
    idx = np.arange(min(nfr, max_frames))
    if nfr > max_frames:
        idx = np.unique(np.linspace(0, nfr - 1, max_frames).astype(int))
    win = np.hanning(nfft).astype(np.float32)
    wnorm = np.sum(win) ** 2 / 4.0  # full-scale sine -> ~0 dB
    P = np.zeros((len(idx), nfft // 2 + 1), np.float32)
    for c in range(x.shape[0]):
        frames = np.lib.stride_tricks.sliding_window_view(x[c], nfft)[::hop]
        extra = None
        if add is not None:
            z = add[c] if n <= add.shape[-1] else np.pad(add[c], (0, n - add.shape[-1]))
            extra = np.lib.stride_tricks.sliding_window_view(z, nfft)[::hop]
        for start in range(0, len(idx), 64):
            sl = slice(start, start + 64)
            fr = frames[idx[sl]]
            if extra is not None:
                fr += extra[idx[sl]]
            P[sl] += np.abs(scipy.fft.rfft(fr * win, workers=2)) ** 2
    P /= x.shape[0] * wnorm
    e = 10 * np.log10(P.sum(1) + 1e-20)
    keep = (e > -100) & (e > np.max(e) - 50)  # skip silent frames
    if keep.sum() < 3:
        keep[:] = True
    freqs = np.arange(nfft // 2 + 1) * sr / nfft
    if stat == "mean":
        return freqs, 10 * np.log10(P[keep].mean(0) + 1e-20)
    db = P[keep].T.copy()
    db += 1e-20
    np.log10(db, out=db)
    p90 = 10 * np.percentile(db, 90, axis=1, overwrite_input=True)
    return freqs, p90


def smooth(v, k):
    k = max(1, int(k) | 1)
    if k == 1:
        return v.copy()
    pad = k // 2
    vp = np.pad(v, pad, mode="edge")
    return np.convolve(vp, np.ones(k) / k, mode="valid")


def auto_crossover(cutoff_hz):
    """Leave room for the native-rate stopband and the end taper."""
    return float(max(8000, cutoff_hz + 20))


def detect_cutoff(x, sr, nfft=8192):
    """Return dict: detected, cutoff_hz, confidence, drop_db, highest_hz, spectrum."""
    freqs, p90 = long_term_spectrum(x, sr, nfft)
    df = sr / nfft
    s = smooth(p90, round(100 / df))
    nyq = sr / 2
    res = {"detected": False, "cutoff_hz": None, "confidence": 0.0, "drop_db": 0.0,
           "highest_hz": None, "freqs": freqs, "spectrum_db": s}
    band = (freqs >= 4000) & (freqs <= min(10000, nyq))
    if not band.any():
        return res
    ref = float(np.median(s[band]))
    res["ref_db"] = ref
    thr = ref - 40.0
    above = np.nonzero(s > thr)[0]
    if len(above) == 0:
        return res
    hi = int(above.max())  # everything above this bin stays below threshold
    f_hi = float(freqs[hi])
    res["highest_hz"] = f_hi
    # Look for a sustained broadband cliff, not the last nonzero bin.
    # Isolated ultrasonic lines and a flat dither floor can survive a codec LP.
    limit = min(21000, nyq - 800)
    if x.shape[-1] < nfft or ref < -115 or limit < 8500:
        return res
    span = max(1, round(180 / df))
    candidates = np.flatnonzero((freqs >= 8000) & (freqs <= limit))
    contrast = s[candidates - span] - s[candidates + span]
    for j in np.argsort(contrast)[::-1]:
        if contrast[j] < 14:
            break
        i = candidates[j]
        if s[i - span] < ref - 36:
            continue
        def level(a, b, q=50):
            return float(np.percentile(s[i + round(a/df):i + round(b/df)], q))
        pre = level(-650, -180)
        drop = pre - level(180, 700)
        if pre < ref - 32 or drop < 19 or pre - np.percentile(s[i + span:], 90) < 16:
            continue
        # Locate the knee near the start of the decline, including gradual
        # codec skirts. Median pre-edge level resists narrow percussion lines.
        knee = pre - min(15, drop * .42)
        hits = np.flatnonzero(s[i-span:i+span+1] <= knee)
        if not hits.size:
            continue
        edge = i - span + hits[0]
        # Opus may reconstruct a weak shelf between two steep drops.
        # Prefer the earlier edge only if the entire shelf stays suppressed.
        for j0 in range(edge-round(950/df),edge-round(350/df),max(1,round(35/df))):
            before = np.median(s[j0-3*span:j0-span])
            if before-pre < 15 or np.percentile(s[j0+span:edge],90) > before-16:
                continue
            first = np.flatnonzero(s[j0-span:j0+span] < before-13)
            if first.size and first[0] > 0:
                edge = j0-span+first[0]
                drop = float(before-level(180,700))
                break
        fc = float(freqs[edge])
        if not 8000 <= fc <= limit:
            continue
        res.update(detected=True, cutoff_hz=fc, drop_db=drop,
                   confidence=float(np.clip((drop - 15) / 30, 0, 1)))
        break
    return res


def spectrum_for_plot(freqs, db, sr, npts=400, fmin=1000.0):
    """Downsample a spectrum to log-spaced points for drawing."""
    fmax = sr / 2
    f = np.geomspace(fmin, fmax, npts)
    return f.round(1).tolist(), np.interp(f, freqs, db).round(2).tolist()
