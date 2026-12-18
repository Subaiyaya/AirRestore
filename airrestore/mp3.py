"""Full-band CBR MP3 with an explicit LAME gapless frame."""
import ctypes as c
from ctypes.util import find_library
import hashlib
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import threading
import urllib.request

URL = "https://conda.anaconda.org/conda-forge/win-64/lame-3.100-hcfcfb64_1003.tar.bz2"
ARCHIVE = "824988a396b97bb9138823a1b3aabd8326e06da5834b3011253d72bb45fd3a88"
DLL = "af486cff2a070d7d101d4c2c4ec41d2b4fbc45df9453efbf76019054404d4663"
_lock = threading.Lock()


def windows_library():
    root = Path(os.environ.get("AIRRESTORE_HOME", Path.home()/".airrestore"))/"codecs"
    root.mkdir(parents=True, exist_ok=True)
    target = root/("lame-" + DLL[:12] + ".dll")
    with _lock:
        if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == DLL:
            return str(target.resolve())
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            with urllib.request.urlopen(URL, timeout=30) as r:
                blob = r.read(1 << 20)
            if hashlib.sha256(blob).hexdigest() != ARCHIVE:
                raise ValueError("LAME archive SHA-256 mismatch")
            archive = Path(tmp)/"archive"
            archive.write_bytes(blob)
            with tarfile.open(archive, "r:bz2") as tar:
                for name, dest in (("info/licenses/COPYING", root/"LAME-COPYING.txt"),
                                   ("Library/bin/libmp3lame.dll", target)):
                    data = tar.extractfile(name).read()
                    if dest == target and hashlib.sha256(data).hexdigest() != DLL:
                        raise ValueError("LAME library SHA-256 mismatch")
                    stage = Path(tmp)/"stage"
                    stage.write_bytes(data)
                    os.replace(stage, dest)
    return str(target.resolve())


def encode(path, samples, sr):
    import numpy as np
    name = windows_library() if sys.platform == "win32" else find_library("mp3lame")
    if not name:
        raise RuntimeError("Install libmp3lame or choose WAV/FLAC")
    lib = c.CDLL(name)
    lib.lame_init.restype = c.c_void_p
    handle = c.c_void_p(lib.lame_init())
    if not handle:
        raise MemoryError("LAME")
    try:
        channels = samples.shape[0]
        if channels not in (1, 2):
            raise ValueError("MP3 needs mono or stereo")
        for option, value in dict(in_samplerate=sr, out_samplerate=sr, num_channels=channels,
                                  brate=320, quality=0, lowpassfreq=-1, experimentalY=0).items():
            if getattr(lib, "lame_set_"+option)(handle, value) < 0:
                raise ValueError(option)
        if lib.lame_init_params(handle) < 0:
            raise ValueError("LAME settings")
        buf = c.create_string_buffer(100000)
        with open(path, "wb") as out:
            def write(n):
                if not 0 <= n <= len(buf):
                    raise RuntimeError("MP3 encode failure")
                out.write(buf.raw[:n])
            for i in range(0, samples.shape[1], 65536):
                pcm = np.ascontiguousarray(samples[:, i:i+65536], dtype="float32")
                left = c.c_void_p(pcm[0].ctypes.data)
                right = c.c_void_p(pcm[-1].ctypes.data)
                write(lib.lame_encode_buffer_ieee_float(handle, left, right, pcm.shape[1], buf, len(buf)))
            write(lib.lame_encode_flush(handle, buf, len(buf)))
            lib.lame_get_lametag_frame.restype = c.c_size_t
            tag = lib.lame_get_lametag_frame(handle, buf, c.c_size_t(len(buf)))
            if not 0 < tag <= out.tell():
                raise RuntimeError("Missing LAME gapless metadata")
            out.seek(0)
            write(tag)
    finally:
        lib.lame_close(handle)
