"""Decode (ffmpeg / soundfile) and encode audio. Arrays are float32 [channels, samples]."""
import os
import shutil
import subprocess
import tempfile

import numpy as np
import soundfile as sf

FORMATS = {
    # key: (soundfile format, subtype, extension, clips?)
    "wav24": ("WAV", "PCM_24", ".wav", True),
    "wav32f": ("WAV", "FLOAT", ".wav", False),
    "flac24": ("FLAC", "PCM_24", ".flac", True),
}


def find_ffmpeg(name="ffmpeg"):
    p = shutil.which(name)
    if not p:
        raise RuntimeError("找不到 ffmpeg，請確認 ffmpeg 已安裝並在 PATH 中。")
    return p


def decode(path, ffmpeg="ffmpeg"):
    """Return (x[ch, n] float32, sr). Native sample rate and channel count are kept."""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"找不到檔案：{path}")
    ext = os.path.splitext(path)[1].lower()
    if ext in (".wav", ".flac", ".aif", ".aiff"):
        try:
            x, sr = sf.read(path, dtype="float32", always_2d=True)
            return np.ascontiguousarray(x.T), int(sr)
        except Exception:
            pass  # fall through to ffmpeg
    exe = find_ffmpeg(ffmpeg)
    fd, tmp = tempfile.mkstemp(suffix=".wav", prefix="airrestore_")
    os.close(fd)
    try:
        cmd = [exe, "-v", "error", "-nostdin", "-y", "-protocol_whitelist", "file,pipe", "-i", path, "-map", "0:a:0",
               "-c:a", "pcm_f32le", "-f", "wav", tmp]
        r = subprocess.run(cmd, capture_output=True, text=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            raise RuntimeError(f"ffmpeg 解碼失敗：{r.stderr.strip()[:500]}")
        x, sr = sf.read(tmp, dtype="float32", always_2d=True)
        return np.ascontiguousarray(x.T), int(sr)
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def peak_dbfs(x):
    p = float(np.max(np.abs(x))) if x.size else 0.0
    return 20 * np.log10(max(p, 1e-12))


def true_peak(x):
    """4x peak estimate, 48 taps per fractional phase, zero extension."""
    from scipy.signal import firwin
    h = (4 * firwin(193, .25, window=("kaiser", 9))).astype(np.float32)
    pk = 0.
    for row in x:
        for a in range(0, len(row), 1 << 19):
            b = min(len(row), a + (1 << 19))
            z = row[max(0, a-24):b+24]
            if not np.isfinite(z).all():
                raise ValueError("音訊含 NaN 或 Inf")
            pk = max(pk, float(np.max(np.abs(z))))
            for phase in (1, 2, 3):
                y = np.convolve(z, h[phase::4], "full")
                left = min(a, 24) + 24
                pk = max(pk, float(np.max(np.abs(y[left:left+b-a]))))
    return pk


def protect(x, bypass=False):
    pk = true_peak(x)
    gain = 10 ** (-.1 / 20) / pk if pk >= .999999 and not bypass else 1.
    return (x if gain == 1 else x * gain), {
        "true_peak_dbtp": round(20 * np.log10(max(pk * gain, 1e-12)), 5),
        "gain_db": float(20 * np.log10(gain))}


def write(path, x, sr, fmt="wav24", bypass=False):
    """Transparent bypass unless integer conversion itself would clip."""
    sfmt, subtype, _ext, clips = FORMATS[fmt]
    safe = not clips or (x.max(initial=0) < 1 and x.min(initial=0) >= -1)
    # A float decoder can yield values between PCM24 codes (or above 0 dBFS).
    # Preserve these samples on skipped WAVs rather than quantizing them.
    if bypass and fmt == "wav24":
        for a in range(0, x.shape[1], 1 << 18):
            codes = x[:, a:a+(1 << 18)] * 8388608.
            if not safe or not np.array_equal(codes, np.rint(codes)):
                subtype, safe = "FLOAT", True
                break
    x, info = protect(x, bypass and safe)
    info["output_subtype"] = subtype
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with sf.SoundFile(path, "w", samplerate=sr, channels=x.shape[0], format=sfmt, subtype=subtype) as stream:
        for a in range(0, x.shape[1], 1 << 19):
            stream.write(np.ascontiguousarray(x[:, a:a+(1 << 19)].T))
    return {"peak_dbfs": round(peak_dbfs(x), 2), "clipped": False, **info}
