"""Public release checks. No downloads or accelerator required."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from airrestore import pipeline as p, quick


class ReleaseChecks(unittest.TestCase):
    def test_distinct_engines(self):
        self.assertEqual(p.load_config()["engine"], "overtone")
        self.assertEqual(len({p.load_config(k)["model_path"] for k in ("overtone", "apollo", "lew")}), 3)

    def test_bad_download_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            bad = Path(temp)/"model.safetensors"
            bad.write_bytes(b"invalid")
            with patch.object(p, "OT", bad):
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    p.ensure_model(p.load_config())

    def test_no_external_path_options(self):
        for opts in ('{"path":"arbitrary"}', '{"amount":99}', '{"format":"invalid"}'):
            with self.assertRaises(ValueError):
                quick.options({"X-Settings":opts})

    def test_web_files(self):
        web = Path(quick.__file__).parent/"web"
        for name in ("index.html","quick.html","art/logo-light.svg","art/paper_white.png"):
            self.assertTrue((web/name).is_file())

