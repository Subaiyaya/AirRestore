"""Windows provisioning and distribution invariants, without network or GPU."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import tempfile
import shutil
import subprocess
import unittest
from unittest.mock import patch
import zipfile

from windows import bootstrap as b
from windows.build import check_payload, write_checksum
from windows.release import stage


class Provisioning(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def test_pinned_variants(self):
        for edition in ("CPU", "GPU"):
            deps = b.dependency_list(edition)
            self.assertIn("soundfile==0.14.0", deps)
            self.assertEqual(len([k for k in deps if k.startswith("torch==")]), 1)
            self.assertEqual(any("cu124" in key for key in deps), edition == "GPU")
            for spec in deps.values():
                self.assertRegex(spec["sha256"], r"^[0-9a-f]{64}$")
                self.assertTrue(spec["url"].startswith("https://"))

    def test_manifest_rejects_mismatch_and_resumes(self):
        blob = b"12345678"
        spec = dict(url="https://files.pythonhosted.org/test", size=8,
                    sha256=sha256(blob).hexdigest())
        folder = self.dir / (spec["sha256"] + ".parts")
        folder.mkdir()
        (folder/"0").write_bytes(blob[:4])
        response = BytesIO(blob[4:])
        response.headers = {"Content-Range": "bytes 4-7/8"}
        with patch.object(b, "CHUNK", 4), patch.object(b.urllib.request, "urlopen", return_value=response) as get:
            path = b.fetch(self.dir, spec)
            self.assertEqual(path.read_bytes(), blob)
            self.assertEqual(get.call_args.args[0].get_header("Range"), "bytes=4-7")
            self.assertEqual(b.fetch(self.dir,spec), path)
            get.assert_called_once()
        path.write_bytes(b"bad data")
        with patch.object(b.urllib.request, "urlopen", return_value=BytesIO(b"bad data")):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                b.fetch(self.dir, spec)

    def test_no_generated_shims_or_metadata(self):
        for name in ("torchrun.exe", "direct_url.json", "cudart.dll", "library.pyd", "cache.whl"):
            path = self.dir / name
            path.touch()
            with self.assertRaises(ValueError):
                check_payload(self.dir, False)
            path.unlink()
        (self.dir/"apollo-universal.ckpt").touch()
        with self.assertRaises(ValueError):
            check_payload(self.dir, False)
        check_payload(self.dir, True)

    def test_wheel_path_escape_rejected(self):
        p = self.dir/"test.whl"
        with zipfile.ZipFile(p,"w") as z:
            z.writestr("../escape", "x")
        with self.assertRaises(ValueError):
            b.unpack(p, self.dir/"out")
        self.assertFalse((self.dir/"escape").exists())

    def test_offline_second_start(self):
        p = self.dir/"small.whl"
        with zipfile.ZipFile(p,"w") as z:
            z.writestr("package/data.txt", b"ok")
        with patch.object(b,"dependency_list",return_value={"example":{"size":2}}):
            with patch.object(b, "fetch", return_value=p) as fetch:
                first=b.provision(self.dir,"CPU")
                self.assertEqual((first/"package/data.txt").read_bytes(),b"ok")
                self.assertEqual(first,b.provision(self.dir,"CPU"))
                fetch.assert_called_once()


class PublicChecksums(unittest.TestCase):
    def test_build_and_release_are_sha256sum_compatible(self):
        with tempfile.TemporaryDirectory() as tmp:
            dist = Path(tmp) / "dist"
            private = dist / "private"
            private.mkdir(parents=True)
            (private / "AirRestore-CPU-Lew-Local-Setup.exe").write_bytes(b"local")
            for edition in ("CPU", "GPU"):
                path = dist / f"AirRestore-{edition}-Setup.exe"
                path.write_bytes(edition.encode("ascii"))
                write_checksum(path, path.with_suffix(".sha256"))
            stage(dist)
            self.assertEqual(len(list((dist / "assets").iterdir())), 4)
            for edition in ("CPU", "GPU"):
                path = dist / f"AirRestore-{edition}-Setup.exe"
                expected = sha256(path.read_bytes()).hexdigest() + "  " + path.name + "\n"
                for check in (path.with_suffix(".sha256"), dist / "assets" / (path.name + ".sha256")):
                    self.assertEqual(check.read_bytes(), expected.encode("ascii"))
                    if shutil.which("sha256sum"):
                        subprocess.run(["sha256sum", "-c", check.name], cwd=check.parent, check=True)

    def test_private_installer_has_no_public_checksum(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "private"
            folder.mkdir()
            for name in ("AirRestore-CPU-Setup.exe", "AirRestore-GPU-Lew-Local-Setup.exe"):
                path = folder / name
                path.write_bytes(b"local only")
                with self.assertRaises(ValueError):
                    write_checksum(path, path.with_suffix(".sha256"))
            self.assertFalse(list(folder.glob("*.sha256")))


class SharedDesktop(unittest.TestCase):
    def test_upgrade_cross_edition_and_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shared = root / "shared"
            old = root / "AirRestore-WebSetup-GPU"
            old.mkdir()
            specs = {}
            for name in ("one", "two"):
                blob = name.encode()
                (old / name).write_bytes(blob)
                specs[name] = (sha256(blob).hexdigest(), "https://example.org/" + name)
            messages = []
            with patch.object(b, "MODELS", specs), patch.object(b.urllib.request, "urlopen") as get:
                self.assertTrue(b.models(shared, [old], messages.append))
                self.assertIn("已找到之前下載的模型，略過下載", messages)
                shutil.rmtree(old)
                self.assertTrue(b.models(shared, [], messages.append))
                get.assert_not_called()
                (shared / "one").write_bytes(b"bad")
                get.return_value = BytesIO(b"one")
                self.assertFalse(b.models(shared, [], messages.append))
                get.assert_called_once_with(specs["one"][1], timeout=90)
                self.assertEqual((shared / "one").read_bytes(), b"one")
                (shared / "one").unlink()
                get.return_value = BytesIO(b"bad")
                with self.assertRaises(ValueError):
                    b.models(shared, [], messages.append)
                self.assertFalse((shared / "one").exists())

    def test_import_pinned_runtime_without_trusting_legacy_marker(self):
        import json
        deps = {"example": {"size": 3}}
        key = sha256(json.dumps(deps, sort_keys=True).encode()).hexdigest()[:20]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = root / "old"
            tree = old / "AirRestoreRuntime" / key
            tree.mkdir(parents=True)
            (tree / "module.py").write_bytes(b"abc")
            pin = b.integrity.tree_digest(tree)
            with patch.object(b, "TREES", {key: pin}), patch.object(b, "dependency_list", return_value=deps), \
                    patch.object(b, "fetch", side_effect=RuntimeError("network")) as get:
                ready = b.provision(root, "GPU", sources=[old])
                get.assert_not_called()
                self.assertEqual((ready / "module.py").read_bytes(), b"abc")
                for path in (tree, ready):
                    (path / "module.py").write_bytes(b"bad")
                    path.with_suffix(".sha256").write_text(b.integrity.tree_digest(path))
                with self.assertRaisesRegex(RuntimeError, "network"):
                    b.provision(root, "GPU", sources=[old])

    def test_find_both_old_layouts(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp)
            programs = local / "Programs"
            current = programs / "AirRestore-WebSetup-CPU-1.6.3"
            current.mkdir(parents=True)
            for name in ("AirRestore-WebSetup-GPU", "AirRestore-WebSetup-CPU-1.5.1",
                         "AirRestore-WebSetup-GPU-1.6.1", "AirRestore-WebSetup-CPU-1.6.2"):
                legacy = programs / name
                legacy.mkdir()
                self.assertIn(legacy, list(b.installations(current, local)))

    @unittest.skipUnless(__import__("os").name == "nt", "Windows kernel mutex")
    def test_windows_purge_no_residue(self):
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp)
            root = local / "AirRestore"
            shared = root / "shared"
            for name in ("models", "AirRestoreRuntime"):
                (shared / name).mkdir(parents=True)
                (shared / name / "data").touch()
            (shared / "setup.lock").touch()
            b.purge_shared(local)
            self.assertFalse(root.exists())
            b.purge_shared(local)
            self.assertFalse(root.exists())
            shared.mkdir(parents=True)
            (shared / "keep").touch()
            b.purge_shared(local)
            self.assertEqual(list(shared.iterdir()), [shared / "keep"])
