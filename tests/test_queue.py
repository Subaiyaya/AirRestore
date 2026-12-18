"""Codec passband, range verification and output folder capabilities."""
import hashlib
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import soundfile as sf

from airrestore import audio_io, links, link_tools


class QueueTests(unittest.TestCase):
    def test_playlist_metadata_only_and_bounds(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pkg = root/"yt_dlp"
            (pkg/"downloader").mkdir(parents=True)
            (pkg/"globals.py").write_text("from types import SimpleNamespace\nplugin_dirs=SimpleNamespace()")
            (pkg/"utils.py").write_text("class MaxDownloadsReached(Exception): pass")
            (pkg/"downloader"/"hls.py").write_text("class HlsFD: can_download=None")
            (pkg/"__init__.py").write_text("""
class YoutubeDL:
    def __init__(self, options):
        assert options['extract_flat'] == 'in_playlist'
        assert options['playlist_items'] == '1:501'
        assert not options['enable_file_urls']
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, url, download):
        assert not download
        if url.endswith('deleted'):
            return {'playlist_count':3,'entries':[None,{'title':'[Deleted video]','url':'https://example.org/x'},
                                                 {'title':'ok','url':'https://example.org/y'}]}
        if url.endswith('unreadable'):
            raise ValueError("unsupported")
        if url.endswith('invalid'):
            return {'entries':[{'url':'file://localhost/invalid'}]}
        return {'entries':[{'url':'https://example.org/track','title':'track'}] *
                (501 if url.endswith('large') else 2)}
""", encoding="ascii")
            with patch.object(link_tools, "downloader", return_value=root):
                items = links.playlist("https://example.org/playlist")
                self.assertEqual(items, [{"link":"https://example.org/track","name":"track"}]*2)
                summary = links.playlist("https://example.org/deleted", details=True)
                self.assertEqual((summary["total"], len(summary["items"]), summary["unavailable"]), (3,1,2))
                self.assertIsNone(links.playlist("https://example.org/playlist", details=True)["total"])
                for name in ("invalid", "large", "unreadable"):
                    with self.assertRaises(links.LinkError):
                        links.playlist("https://example.org/" + name)

    def test_mp3_cbr_and_top_band(self):
        with tempfile.TemporaryDirectory() as folder:
            for sr in (44100, 48000):
                with self.subTest(sr=sr):
                    x = np.random.default_rng(91).normal(0, .08, (2, sr*3)).astype("f")
                    path = Path(folder)/"result.mp3"
                    audio_io.write(path, x, sr, "mp3")
                    y, rate = sf.read(path, always_2d=True)
                    self.assertEqual(rate, sr)
                    self.assertEqual(x.shape, y.T.shape)
                    # MPEG-1 Layer III bitrate index 14 is 320 kbps.
                    data = path.read_bytes()
                    pos = 0
                    if data.startswith(b"ID3"):
                        pos = 10 + sum(data[6+i] << (7*(3-i)) for i in range(4))
                    frames = 0
                    while pos+4 <= len(data) and data[pos] == 255:
                        self.assertEqual(data[pos+1] & 254, 250)
                        self.assertEqual(data[pos+2] >> 4, 14)
                        pos += (144*320000)//sr + ((data[pos+2] >> 1) & 1)
                        frames += 1
                    self.assertGreater(frames, 100)
                    f = np.fft.rfftfreq(len(y), 1/sr)
                    for lo, hi in ((15500,20000),(19800,20000)):
                        def power(a):
                            return np.sum(abs(np.fft.rfft(a)[:, (f >= lo) & (f < hi)])**2)
                        self.assertLess(abs(10*np.log10(power(y.T)/power(x))), 2)

    def test_high_rate_mp3(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"result.mp3"
            info = audio_io.write(path, np.zeros((1, 96000), dtype="f"), 96000, "mp3")
            self.assertEqual((info["output_sr"], info["output_samples"]), (48000, 48000))

    def test_ranges_and_hash(self):
        blob = b"x" * ((4 << 20)+7)
        def read(req, **kw):
            a, b = map(int, req.get_header("Range")[6:].split("-"))
            r = BytesIO(blob[a:b+1])
            r.headers = {"Content-Range": f"bytes {a}-{b}/{len(blob)}"}
            return r
        with tempfile.TemporaryDirectory() as folder, patch("urllib.request.urlopen", side_effect=read):
            path = Path(folder)/"test"
            link_tools.ranges(path, "https://example.org", len(blob), hashlib.sha256(blob).hexdigest(), None)
            self.assertEqual(path.read_bytes(), blob)
            with self.assertRaisesRegex(ValueError, "checksum"):
                link_tools.ranges(path, "https://example.org", len(blob), "0"*64, None)

    def test_only_generated_folder_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(KeyError):
                links.open_saved(folder)
            key = links.remember(folder)
            with patch.object(links.sys, "platform", "win32"), patch.object(links.os, "startfile", create=True) as opened:
                links.open_saved(key)
                opened.assert_called_once_with(str(Path(folder).resolve()))
