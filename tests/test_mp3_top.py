"""Set AIRRESTORE_TOPBAND_INPUT to the authorized decoded trailer, never ship it."""
import hashlib
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np
import soundfile as sf
from scipy.signal import welch

from airrestore import audio_io, pipeline


TRAILER = Path(os.environ.get("AIRRESTORE_TOPBAND_INPUT", Path(__file__).parent/"fixtures"/"tears-48000.wav"))


class TopBand(unittest.TestCase):
    @unittest.skipUnless(TRAILER.is_file() or "AIRRESTORE_TOPBAND_INPUT" in os.environ, "external 48 kHz trailer required")
    def test_real_trailer_mp3(self):
        source = TRAILER
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),
                         "edcb7bf33820ff1f9f351f895dfca15623f1e6775dae0c521499884937fcc0bd")
        cfg = pipeline.load_config()
        with tempfile.TemporaryDirectory() as tmp:
            wav, mp3 = Path(tmp)/"fixed.wav", Path(tmp)/"fixed.mp3"
            def factory():
                return pipeline.make_runner(cfg)
            stats = pipeline.render_file(source, wav, pipeline.DEFAULTS, factory, cfg)
            self.assertEqual(stats["cutoff_hz"], 20062.5)
            result = pipeline.render_file(source, mp3, dict(pipeline.DEFAULTS, format="mp3"), factory, cfg)
            self.assertFalse(result["band_loss"])

            def power(path):
                x, sr = sf.read(path, dtype="float32", always_2d=True)
                self.assertEqual(sr, 48000)
                self.assertEqual(x.shape, (1913696, 2))
                f, p = welch(x.T, sr, nperseg=8192, noverlap=4096, window="hann")
                return np.array([10*np.log10(p[:, (f >= lo) & (f < hi)].sum(1).mean()*f[1])
                                 for lo, hi in [(20100,20300), (20300,20500), (20500,22000)]])
            dry, ref, encoded = map(power, (source, wav, mp3))
            print("WAV:", ref, "MP3:", encoded, "delta:", encoded-ref)
            for i, label in enumerate(("20.1-20.3", "20.3-20.5", "20.5-22")):
                with self.subTest(kHz=label):
                    self.assertGreater(encoded[i]-dry[i], 10)
                    self.assertLess(abs(encoded[i]-ref[i]), 2)

    def test_full_band_synthetic(self):
        with tempfile.TemporaryDirectory() as tmp:
            x = np.random.default_rng(16).normal(0, .06, (2, 96000)).astype("f")
            info = audio_io.write(Path(tmp)/"full.mp3", x, 48000, "mp3")
            self.assertFalse(info["band_loss"])
