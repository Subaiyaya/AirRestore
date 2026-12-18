"""Startup repair and cache-corruption regression tests without network access."""
import hashlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import numpy as np

from airrestore import integrity, pipeline, link_tools as tools
from windows import bootstrap, build


class Verification(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)

    def test_startup_checks_both_models_even_if_timestamp_unchanged(self):
        ot, ap = self.root/"ot", self.root/"apollo"
        original = b"verified bytes"
        sha = hashlib.sha256(original).hexdigest()
        for path in (ot, ap):
            path.write_bytes(original)
            stamp = path.stat().st_mtime_ns
            pipeline.file_sha256(path)
            path.write_bytes(b"x"*len(original))
            os.utime(path, ns=(stamp, stamp))
        with patch.object(pipeline, "OT", ot), patch.object(pipeline, "OT_SHA", sha), \
                patch.object(pipeline, "OFFICIAL", ap), patch("airrestore.infer.OFFICIAL_SHA", sha), \
                patch("urllib.request.urlopen", side_effect=lambda *a, **k: io.BytesIO(original)) as fetch:
            pipeline.verify_desktop_models()
            pipeline.verify_desktop_models()
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(ot.read_bytes(), original)
            self.assertEqual(ap.read_bytes(), original)

    def test_bad_replacement_never_activated(self):
        ot = self.root/"model"
        ot.write_bytes(b"broken")
        with patch.object(pipeline, "OT", ot), patch("urllib.request.urlopen", return_value=io.BytesIO(b"bad")):
            with self.assertRaisesRegex(RuntimeError, "overtone"):
                pipeline.verify_desktop_models()
            self.assertEqual(ot.read_bytes(), b"broken")
            self.assertEqual(list(self.root.iterdir()), [ot])

    def test_executable_verified_before_use(self):
        archive = self.root/"ffmpeg.zip"
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("bin/ffmpeg.exe", b"expected")
        with patch.object(tools.sys, "platform", "win32"), \
                patch.dict(tools.BINARY_SHA, ffmpeg=hashlib.sha256(b"expected").hexdigest()), \
                patch("urllib.request.urlopen", return_value=io.BytesIO(archive.read_bytes())) as get, \
                patch.object(tools, "FFMPEG", ("https://example.org/wheel", integrity.digest(archive))):
            actual = tools.binary_path(self.root, "ffmpeg")
            actual.touch()
            tools.verify_cached(self.root)
            self.assertEqual(tools.executable(self.root, "ffmpeg").read_bytes(), b"expected")
            get.assert_called_once()
            actual.write_bytes(b"tampered")
            with patch.object(tools, "fetch", side_effect=ValueError("checksum")):
                with self.assertRaisesRegex(ValueError, "checksum"):
                    tools.executable(self.root, "ffmpeg")

    def test_empty_or_changed_package_repaired_even_on_same_version(self):
        folder = self.root/tools.PIN
        folder.mkdir()
        (self.root/"version").write_text(tools.PIN)
        sample = self.root/"mock.whl"
        with zipfile.ZipFile(sample, "w") as z:
            z.writestr("yt_dlp/__init__.py", b"verified")
        expected = self.root/"valid"
        with zipfile.ZipFile(sample) as z:
            z.extractall(expected)
        spec = ("https://example.org/yt.whl", integrity.digest(sample))
        with patch.object(tools, "INITIAL", [spec]), \
                patch.object(tools, "PACKAGE_SHA", integrity.tree_digest(expected)), \
                patch("urllib.request.urlopen", side_effect=lambda *a, **k: io.BytesIO(sample.read_bytes())) as get, \
                patch.object(tools.subprocess, "run") as smoke:
            tools.verify_cached(self.root)
            self.assertEqual((folder/"yt_dlp/__init__.py").read_bytes(), b"verified")
            (folder/"extra.py").touch()
            tools.downloader(self.root)
            self.assertFalse((folder/"extra.py").exists())
            tools.verify_cached(self.root)
            self.assertEqual(get.call_count, 2)
            self.assertEqual(smoke.call_count, 2)

    def test_runtime_bit_flip(self):
        wheel = self.root/"runtime.whl"
        with zipfile.ZipFile(wheel, "w") as z:
            z.writestr("pkg/lib.py", b"valid")
        with patch.object(bootstrap, "dependency_list", return_value={"mock":{"size":5}}), \
                patch.object(bootstrap, "fetch", return_value=wheel) as get:
            ready = bootstrap.provision(self.root, "CPU")
            (ready/"pkg/lib.py").write_bytes(b"false")
            self.assertEqual(bootstrap.provision(self.root, "CPU"), ready)
            self.assertEqual((ready/"pkg/lib.py").read_bytes(), b"valid")
            self.assertEqual(get.call_count, 2)

    def test_valid_but_wrong_audio_never_reused(self):
        src = self.root/"source"
        src.write_bytes(b"sample")
        with patch.object(pipeline, "CACHE_DIR", str(self.root)):
            pipeline.save_cache(src, pipeline.OT, np.zeros((1,1024)), {})
            self.assertIsNotNone(pipeline.load_cache(src, pipeline.OT))
            audio = Path(pipeline.cache_dir_for(src))/"model_out.flac"
            pipeline.sf.write(audio, np.ones(1024)*.25, 44100)
            self.assertIsNone(pipeline.load_cache(src, pipeline.OT))

    def test_public_payload_rejects_unknown_model_or_audio(self):
        for name in ("apollo-c68bd80.bin","overtone-base.safetensors","other.ckpt","clip.mka","mix.wav"):
            path = self.root/name
            path.touch()
            with self.assertRaises(ValueError):
                build.check_payload(self.root, False)
            path.unlink()
