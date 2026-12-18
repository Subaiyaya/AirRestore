"""Provision the user's local runtime from pinned publisher wheels, never from a build tree."""
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import urllib.request
import urllib.parse
import zipfile

from airrestore import integrity

CHUNK = 8 << 20


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def dependency_list(edition):
    lock = json.loads(Path(__file__).with_name("wheels.json").read_text(encoding="utf8"))
    if edition not in ("CPU", "GPU"):
        raise ValueError("Unknown edition")
    skip = ({"torch==2.16.0", "sympy==1.14.0", "setuptools==84.2.1"} if edition == "GPU"
            else {"torch==2.6.0+cu124", "sympy==1.13.1"})
    return {k: v for k, v in lock.items() if k not in skip}


def fetch(cache, item):
    url, size, sha = item["url"], item["size"], item["sha256"]
    if urllib.parse.urlsplit(url).scheme != "https" or urllib.parse.urlsplit(url).hostname not in (
            "files.pythonhosted.org", "download-r2.pytorch.org"):
        raise ValueError("Unexpected package origin")
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / (sha + ".whl")
    if target.exists() and target.stat().st_size == size and digest(target) == sha:
        return target
    # Persist completed ranges across interruptions. No archive is loaded before verification.
    partdir = cache / (sha + ".parts")
    partdir.mkdir(exist_ok=True)
    count = (size + CHUNK - 1) // CHUNK

    def download(index):
        path = partdir / str(index)
        a, b = index*CHUNK, min(size, (index+1)*CHUNK)
        if path.is_file() and path.stat().st_size == b-a:
            return path
        for attempt in range(4):
            try:
                req = urllib.request.Request(url)
                if count > 1:
                    req.add_header("Range", f"bytes={a}-{b-1}")
                with urllib.request.urlopen(req, timeout=90) as r:
                    if count > 1 and r.headers.get("Content-Range") != f"bytes {a}-{b-1}/{size}":
                        raise OSError("Bad Content-Range")
                    blob = r.read(b-a+1)
                    if len(blob) != b-a:
                        raise OSError("Short download")
                path.write_bytes(blob)
                return path
            except OSError:
                if attempt == 3:
                    raise
                time.sleep(2**attempt)

    with tempfile.NamedTemporaryFile(delete=False, dir=cache) as temp:
        tmp = Path(temp.name)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool, tmp.open("wb") as f:
            for i, path in enumerate(pool.map(download, range(count)), 1):
                f.write(path.read_bytes())
                if count > 1:
                    print(f"\r  {100*i/count:.0f}% ", end="", flush=True)
        if digest(tmp) != sha:
            shutil.rmtree(partdir)
            raise ValueError("Package SHA-256 mismatch. Restart to download again.")
        os.replace(tmp, target)
        shutil.rmtree(partdir)
        print("verified", flush=True)
        return target
    finally:
        tmp.unlink(missing_ok=True)


def unpack(wheel, folder):
    # These exact purelib/platlib wheels need no generated CLI shims or build metadata.
    with zipfile.ZipFile(wheel) as archive:
        for info in archive.infolist():
            parts = info.filename.split("/")
            if info.is_dir():
                continue
            if parts[0].endswith(".data"):
                if parts[1] not in ("purelib", "platlib"):
                    continue
                parts = parts[2:]
            if any(not x or x in (".", "..") or ":" in x or "\\" in x for x in parts):
                raise ValueError("Invalid wheel member")
            dest = folder.joinpath(*parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as src, dest.open("xb") as dst:
                shutil.copyfileobj(src, dst, 1 << 20)


def provision(root, edition):
    deps = dependency_list(edition)
    key = hashlib.sha256(json.dumps(deps, sort_keys=True).encode()).hexdigest()[:20]
    runtime = root / "AirRestoreRuntime"
    ready = runtime / key
    if ready.exists():
        print("正在核對執行套件的 SHA-256，請稍候。 Checking runtime files…", flush=True)
    if integrity.verified(ready):
        return ready
    if ready.exists():
        print("執行套件快取未通過 SHA-256 核對，正在重新取得，請保持網路連線。", flush=True)
    runtime.mkdir(exist_ok=True)
    cache = runtime / "download"
    print(f"Preparing {edition} runtime ({sum(x['size'] for x in deps.values())/1e6:.0f} MB). "
          "Restart to resume if interrupted.", flush=True)
    if edition == "GPU":
        print("PyTorch CUDA build. NVIDIA terms and download details: dependencies.md", flush=True)
    with tempfile.TemporaryDirectory(dir=runtime) as tmp:
        folder = Path(tmp) / "packages"
        folder.mkdir()
        for i, (name, item) in enumerate(deps.items(), 1):
            print(f"[{i}/{len(deps)}] {name}", flush=True)
            wheel = fetch(cache, item)
            unpack(wheel, folder)
        print("正在建立已驗證套件的 SHA-256 紀錄。 Verifying installed files…", flush=True)
        integrity.activate(folder, ready, integrity.tree_digest(folder))
    shutil.rmtree(cache, ignore_errors=True)
    return ready


if __name__ == "__main__":
    print("Use start.py to launch AirRestore.")
