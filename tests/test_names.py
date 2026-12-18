"""Queue filenames and per-song exports, without a network connection."""
import tempfile
import unittest
from pathlib import Path

from airrestore.links import output_name, save


class Names(unittest.TestCase):
    def test_windows(self):
        for stem in ("NUL", "aux", "LPT1.live", "com²", "CON .track"):
            self.assertEqual(output_name(stem, ".wav"), "_" + stem + ".wav")
        self.assertEqual(output_name(" …星空：夜🌌／光. ", ".mp3"), "…星空：夜🌌／光.mp3")
        self.assertEqual(output_name('a<>:"/\\|?*\0b', ".wav"), "a_b.wav")
        self.assertEqual(output_name("...", ".wav"), "AirRestore.wav")
        self.assertEqual(output_name("雨の日", ".flac", True), "雨の日_AirRestore.flac")

    def test_collision(self):
        self.assertEqual(output_name("Song", ".wav", used=["SONG.WAV", "song (2).wav"]), "Song (3).wav")
        name = "あ🌤️" * 500
        first = output_name(name, ".mp3", True)
        second = output_name(name, ".mp3", True, [first])
        self.assertTrue(second.startswith("あ🌤️"))
        self.assertTrue(second.endswith("_AirRestore (2).mp3"))
        self.assertLessEqual(len(second.encode()), 180)
        self.assertNotIn("�", second)

    def test_export_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "output.wav"
            source.write_bytes(bytes(range(256)))
            for target in ["夜_🌙.wav", "夜_🌙 (2).wav"]:
                folder, name = save(root, None, source, "夜/🌙")
                self.assertEqual(name, target)
                self.assertEqual((Path(folder)/name).read_bytes(), source.read_bytes())
