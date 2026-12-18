"""Offline link checks using synthetic audio and a local HTTP server."""
import hashlib
import io
import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import shutil
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

import numpy as np
import soundfile as sf

from airrestore import integrity, links, link_tools, link_worker, server
from space.app import Trial


class Downloader(unittest.TestCase):
    def test_cancel_tool_progress_does_not_write_twice(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from airrestore import quick
        url = b"https://www.youtube.com/watch?v=WwHux5QZfC8"
        for where in ("write", "flush"):
            with self.subTest(where=where):
                h = Mock(headers={"Content-Length": str(len(url))}, rfile=io.BytesIO(url))
                getattr(h.wfile, where).side_effect = [None, ConnectionAbortedError(10053, "aborted")]
                with patch.object(links, "wait", return_value=SimpleNamespace(not_done=True)), \
                     patch.object(link_tools, "downloader"), patch.object(link_tools, "executable"), \
                     patch.object(links, "retrieve") as retrieve:
                    quick.handle(h, False, {}, None, None, remote=True)
                self.assertEqual(h.wfile.write.call_count, 2)
                self.assertNotIn(b'"error"', h.wfile.write.call_args.args[0])
                retrieve.assert_not_called()

    def test_upstream_disconnect_still_reports_tool_error(self):
        with patch.object(link_tools, "downloader", side_effect=ConnectionResetError()), \
             patch.object(link_tools, "executable"):
            with self.assertRaisesRegex(links.LinkError, "toolError"):
                links.prepare("https://example.org/song", Path("."), lambda _: None)

    def test_policy(self):
        for url in ("file://localhost/clip.wav", "http://localhost/", "http://127.0.0.1/",
                    "https://name:secret@example.org/", "https://example.org:1234/a",
                    "ftp://example.org/file", "https://example.org\\@test.net", "https://169.254.169.254"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                link_worker.validate(url)
        link_worker.validate("https://music.youtube.com/watch?v=example")
        with socket.socket() as sock:
            for addr in ("127.0.0.1", "10.0.0.8", "::1", "::ffff:192.168.1.1", "169.254.169.254"):
                with self.assertRaises(PermissionError):
                    link_worker.guard("socket.connect", (sock, (addr, 443)))
        for info, code in [({"availability": "private"}, "privateLink"),
                           ({"availability": "premium_only"}, "privateLink"),
                           ({"availability": "needs_auth"}, "login"),
                           ({"has_drm": True}, "protectedLink"),
                           ({"hls_aes": {"key": "x"}}, "protectedLink"),
                           ({"is_live": True}, "limit"), ({"duration": 1201}, "limit")]:
            with self.assertRaises(ValueError) as error:
                link_worker.check(info)
            self.assertEqual(link_worker.classify(error.exception), code)
        self.assertEqual(link_worker.classify("not available in your country"), "region")

    def test_hash_and_update_failure(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch("urllib.request.urlopen", return_value=io.BytesIO(b"test")):
                link_tools.fetch(root/"ok", "url", hashlib.sha256(b"test").hexdigest())
            with patch("urllib.request.urlopen", return_value=io.BytesIO(b"wrong")):
                with self.assertRaisesRegex(ValueError, "checksum"):
                    link_tools.fetch(root/"bad", "url", "0"*64)
            # Only a verified, usable previous install is eligible for rollback.
            (root/link_tools.PIN).mkdir()
            (root/link_tools.PIN/"cached.py").write_bytes(b"previous")
            pin = patch.object(link_tools, "PACKAGE_SHA", integrity.tree_digest(root/link_tools.PIN))
            pin.start()
            self.addCleanup(pin.stop)
            (root/"version").write_text(link_tools.PIN)
            info = dict(version="2099.1.1", requires_dist=['yt-dlp-ejs==1.2.3; extra == "default"'])
            with patch.object(link_tools, "metadata", return_value=(info, ("url", "0"*64))), \
                    patch.object(link_tools, "fetch", side_effect=ValueError("checksum")):
                with self.assertRaisesRegex(ValueError, "checksum"):
                    link_tools.downloader(root, update=True)
            self.assertEqual(link_tools.downloader(root), root/link_tools.PIN)
            self.assertFalse((root/info["version"]).exists())

    def start(self, handler):
        http = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.server_close)
        self.addCleanup(http.shutdown)
        return "http://127.0.0.1:" + str(http.server_port)

    def post(self, base, path, origin=None, payload=b"https://example.org/song"):
        req = urllib.request.Request(base+path, data=payload, headers={
            "Origin": origin or base, "Content-Type": "application/octet-stream",
            "X-Extension": "url", "X-Settings": '{"amount":0}'})
        with urllib.request.urlopen(req, timeout=30) as response:
            return response.read()

    def test_space_and_foreign_origin_denied(self):
        public = self.start(Trial)
        local = self.start(server.Handler)
        with patch.object(links, "retrieve") as retrieve:
            for path in ("/link", "/link/folder", "/link/update", "/link/file", "/link/list", "/link/open"):
                for base, code in ((public, 404), (local, 403)):
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        self.post(base, path, "https://example.org")
                    self.assertEqual(err.exception.code, code)
            with self.assertRaises(urllib.error.HTTPError) as err:
                self.post(public, "/quick")
            self.assertEqual(err.exception.code, 400)
            self.assertIn(b'"unsupported"', self.post(local, "/link", payload=b"file://localhost/local"))
            retrieve.assert_not_called()

    def test_isolated_extractor(self):
        # A deterministic stand-in for the downloaded wheel, loaded by the real child
        # process. Validate API options, the single-item bound and early denial.
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pkg = root/"yt_dlp"
            (pkg/"downloader").mkdir(parents=True)
            (pkg/"utils.py").write_text("class MaxDownloadsReached(Exception): pass")
            (pkg/"globals.py").write_text("from types import SimpleNamespace\nplugin_dirs=SimpleNamespace()")
            (pkg/"downloader"/"hls.py").write_text(
                "class HlsFD:\n    @classmethod\n    def can_download(cls, manifest):return True\n")
            (pkg/"__init__.py").write_text("""
from pathlib import Path
from .utils import MaxDownloadsReached
from .downloader.hls import HlsFD

class YoutubeDL:
    def __init__(self, opts):
        self.opts = opts
        assert opts['max_downloads'] == 1 and opts['playlist_items'] == '1'
        assert opts['noplaylist'] and opts['format'] == 'bestaudio/best'
        assert not any(opts.get(k) for k in ('cookiefile','cookiesfrombrowser','geo_bypass',
                                             'enable_file_urls','allow_unplayable_formats'))
    def __enter__(self): return self
    def __exit__(self, *a): pass
    def extract_info(self, url, download):
        assert download
        if url.endswith('/encrypted'):
            HlsFD.can_download('#EXT-X-KEY:METHOD=AES-128,URI="key"')
        info = {'protocol': 'https', 'availability':'public', 'title':'Sample: title'}
        if url.endswith('/paid'):
            info['availability'] = 'premium_only'
        if url.endswith('/large'):
            info['filesize'] = 257 << 20
        self.process_info(info)
    def process_info(self, info):
        file = Path(self.opts['outtmpl'])
        file.write_bytes(b'synthetic sample')
        self.opts['progress_hooks'][0]({'status':'finished','filename':str(file)})
        raise MaxDownloadsReached()
""", encoding="ascii")
            for name, reason in (("encrypted","protectedLink"), ("paid","privateLink"), ("large","limit")):
                with self.assertRaisesRegex(links.LinkError, reason):
                    links.retrieve("https://example.org/"+name, root, root, "", lambda _: None)
                self.assertFalse((root/"track.media").exists())
            links.retrieve("https://example.org/album", root, root, "", lambda _: None)
            self.assertEqual((root/"track.media").read_bytes(), b"synthetic sample")
            self.assertEqual(links.media_title(root), "Sample: title")

    def test_local_stream_and_original(self):
        base = self.start(server.Handler)
        wave = io.BytesIO()
        sr = 44100
        sf.write(wave, .1*np.sin(2*np.pi*330*np.arange(sr)/sr), sr,
                 format="WAV", subtype="PCM_16")

        title = ""

        def recorded(url, folder, package, deno, emit):
            self.assertEqual(url, "https://example.org/song")
            emit({"stage": "download", "bytes": len(wave.getvalue())})
            (folder/"track.media").write_bytes(wave.getvalue())
            (folder/"title.txt").write_text(title, encoding="utf8")

        with tempfile.TemporaryDirectory() as tmp, patch.object(links, "OUTPUT", Path(tmp)), \
                patch.object(link_tools, "downloader", return_value=Path(tmp)), \
                patch.object(link_tools, "executable", return_value=shutil.which("ffmpeg")), \
                patch.object(links, "retrieve", side_effect=recorded):
            response = io.BytesIO(self.post(base, "/link"))
            stages = []
            while True:
                item = json.loads(response.readline())
                self.assertNotIn("error", item)
                if item.get("done"):
                    break
                stages.append(item["stage"])
            self.assertLess(stages.index("download"), stages.index("check"))
            saved = Path(item["saved"])
            self.assertEqual(saved.parent, Path(tmp))
            self.assertGreater((saved/"original.mka").stat().st_size, 0)
            self.assertEqual(sf.info(io.BytesIO(response.read(item["dry"]))).frames, sr)
            result = response.read()
            self.assertEqual(result, (saved/"AirRestore.wav").read_bytes())
            self.assertEqual(sf.info(io.BytesIO(result)).frames, sr)
            self.assertEqual(len(result), item["size"])
            self.assertEqual(item["delay_samples"], 0)

            title = '星空：日本語🌙 / "夏"'
            response = io.BytesIO(self.post(base, "/link"))
            while True:
                item = json.loads(response.readline())
                self.assertNotIn("error", item)
                if item.get("done"):
                    break
            self.assertEqual(item["filename"], "星空：日本語🌙 _ _夏_.wav")
            self.assertEqual((Path(item["saved"])/item["filename"]).read_bytes(), result)
