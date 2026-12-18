"""Local integration check for embedded Colab queue. Requires ipywidgets and ffmpeg."""
import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import Mock
import zipfile


def test_notebook():
    repo = Path(__file__).resolve().parents[1]
    cells = json.loads((repo / "colab/AirRestore.ipynb").read_text("utf8"))["cells"]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        pkg = root / "airrestore"
        pkg.mkdir()
        ns = dict(root=root, pkg=pkg, os=os, sys=sys, Path=Path, tempfile=tempfile)
        sys.modules["google.colab"] = Mock()
        with contextlib.redirect_stdout(io.StringIO()):
            for cell in cells:
                source = "".join(cell["source"])
                if source.startswith(("#@title Source", "#@title 伴奏")):
                    exec(source, ns)
        fixture = repo / "docs/assets/demo_audio/reference.wav"
        jobs = ns["jobs"]
        ns["fmt"].value = "wav24"
        for n in range(2):
            jobs.append(dict(name="月🌙", stem="月🌙", state="等待中", path=fixture))
        jobs.append(dict(name="連結", url="https://example.org/song", state="等待中"))
        call = ns["call"]

        async def local_call(args, text=""):
            if args[0] == "-c":
                folder = Path(args[-1])
                (folder / "title.txt").write_text("海:風🌊", encoding="utf8")
                shutil.copyfile(fixture, folder / "input.wav")
                return ""
            return await call(args, text)

        ns["call"] = local_call
        asyncio.run(ns["run_batch"]())
        assert [j["state"] for j in jobs] == ["完成"] * 3, jobs
        names = ["月🌙.wav", "月🌙 (2).wav", "海_風🌊.wav"]
        assert [j["result"].name for j in jobs] == names
        for job in jobs:
            ns["compare"](job)
            assert sum(bool(j.get("player") and j["player"].value) for j in jobs) == 1
            assert bytes(job["player"].value) == job["result"].read_bytes()
            assert job["chart"].count("<polyline") == 2
            job["selector"].value = 0
            assert bytes(job["player"].value) == job["dry"].read_bytes()
        ns["download_all"](None)
        with zipfile.ZipFile(root / "AirRestore.zip") as archive:
            assert archive.namelist() == names
        ns["clear_queue"](None)
        assert not jobs and ns["listening"] is None


if __name__ == "__main__":
    test_notebook()
    print("Colab queue OK")
