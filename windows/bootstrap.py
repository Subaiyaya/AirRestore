"""Provision the user's local runtime from pinned publisher wheels, never from a build tree."""
import concurrent.futures
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import threading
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


def fetch(cache, item, advance=None):
    url, size, sha = item["url"], item["size"], item["sha256"]
    if urllib.parse.urlsplit(url).scheme != "https" or urllib.parse.urlsplit(url).hostname not in (
            "files.pythonhosted.org", "download-r2.pytorch.org"):
        raise ValueError("Unexpected package origin")
    cache.mkdir(parents=True, exist_ok=True)
    target = cache / (sha + ".whl")
    if target.exists() and target.stat().st_size == size and digest(target) == sha:
        if advance:
            advance(size)
        return target
    # Persist completed ranges across interruptions. No archive is loaded before verification.
    partdir = cache / (sha + ".parts")
    partdir.mkdir(exist_ok=True)
    count = (size + CHUNK - 1) // CHUNK

    def download(index):
        path = partdir / str(index)
        a, b = index*CHUNK, min(size, (index+1)*CHUNK)
        if path.is_file() and path.stat().st_size == b-a:
            if advance:
                advance(b-a)
            return path
        best = 0
        for attempt in range(4):
            try:
                req = urllib.request.Request(url)
                if count > 1:
                    req.add_header("Range", f"bytes={a}-{b-1}")
                with urllib.request.urlopen(req, timeout=90) as r:
                    if count > 1 and r.headers.get("Content-Range") != f"bytes {a}-{b-1}/{size}":
                        raise OSError("Bad Content-Range")
                    blob = bytearray()
                    while len(blob) < b-a:
                        block = r.read(min(256 << 10, b-a-len(blob)+1))
                        if not block:
                            break
                        blob.extend(block)
                        if advance and len(blob) > best:
                            advance(len(blob)-best)
                            best = len(blob)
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
        # Only one large wheel per edition. Bound parallelism for the smaller ones.
        workers = 6 if size > 100 << 20 else 1
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool, tmp.open("wb") as f:
            for path in pool.map(download, range(count)):
                data = path.read_bytes()
                f.write(data)
        if digest(tmp) != sha:
            shutil.rmtree(partdir)
            raise ValueError("Package SHA-256 mismatch. Restart to download again.")
        os.replace(tmp, target)
        shutil.rmtree(partdir)
        return target
    finally:
        tmp.unlink(missing_ok=True)


def unpack(wheel, folder, progress=None, extracted=None):
    # One ZipFile shares its read lock, while inflate and filesystem writes can overlap.
    with zipfile.ZipFile(wheel) as archive:
        entries = []
        parents = set()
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
            parents.add(dest.parent)
            entries.append((info, dest))
        for parent in parents:
            parent.mkdir(parents=True, exist_ok=True)

        def extract(batch):
            for info, dest in batch:
                h = hashlib.sha256()
                with archive.open(info) as src, dest.open("xb") as dst:
                    while data := src.read(1 << 20):
                        dst.write(data)
                        h.update(data)
                        if progress:
                            progress(len(data))
                if extracted is not None:
                    extracted[dest] = (info.file_size, h.hexdigest())

        if not progress:
            extract(entries)
            return
        # Schedule large CUDA DLLs first, then batch small Python files.
        entries.sort(key=lambda pair: -pair[0].file_size)
        total = sum(info.file_size for info, _ in entries)
        progress(0, total)
        big = sum(info.file_size >= 1 << 20 for info, _ in entries)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            batches = [[item] for item in entries[:big]]
            batches.extend(entries[i:i+48] for i in range(big, len(entries), 48))
            for _ in pool.map(extract, batches):
                pass


# Extracted trees of the pinned cp311/win_amd64 wheels. Never trust a
# legacy installation's own adjacent marker as authority for imported code.
TREES = {
    "97edefd4ffb9434b9b25": "2ff85fe73163cf835eec71e7b027cfe3864aab62a6446320fb9a61cb71a64e20",
    "e1e2e11048ce8987b10e": "def47fcadc387debe8539772b1744774dfc374a6555c06e91f8d391eb2110b65",
}
MODELS = {
    "apollo-c68bd80.bin": ("99d9af7f1ff20e63c393035513a655392818d66b4d7fc23d658175c1f15e8d76",
        "https://huggingface.co/JusperLee/Apollo/resolve/c68bd80fdd9c0d93d2f4a833cb154624f660a561/pytorch_model.bin"),
    "overtone-base.safetensors": ("bddbe8fb925fbce7f14025acc6b1fee1a866a19a753e3f6aa68e6af3ffba0ad2",
        "https://huggingface.co/mrfakename/overtone/resolve/332819db0abdbb45bfcbf24c2b83fd90cc3891d9/overtone-base.safetensors"),
}


def installations(root, local):
    yield root
    for edition in ("CPU", "GPU"):
        prefix = "AirRestore-WebSetup-" + edition
        for base in {root.parent, local / "Programs"}:
            yield base / prefix
            for version in ("1.5.", "1.6."):
                yield from base.glob(prefix + "-" + version + "*")
    if os.name == "nt":
        import winreg
        uninstall = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, uninstall) as keys:
                for i in range(winreg.QueryInfoKey(keys)[0]):
                    name = winreg.EnumKey(keys, i)
                    if name.startswith(("AirRestore-WebSetup-CPU", "AirRestore-WebSetup-GPU")):
                        with winreg.OpenKey(keys, name) as key:
                            location = winreg.QueryValueEx(key, "InstallLocation")[0]
                            if location and Path(location).is_absolute():
                                yield Path(location)
        except OSError:
            pass


@contextmanager
def serialized(shared, report):
    # A kernel mutex survives while any waiter holds a handle. Unlike an
    # on-disk lock it cannot leave a file behind or be unlinked under waiters.
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    create.restype = wintypes.HANDLE
    wait = kernel.WaitForSingleObject
    wait.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    wait.restype = wintypes.DWORD
    kernel.ReleaseMutex.argtypes = kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    key = hashlib.sha256(os.path.normcase(str(shared.resolve())).encode()).hexdigest()
    handle = create(None, False, "Global\\AirRestore-" + key)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        while True:
            result = wait(handle, 1000)
            if result in (0, 128):  # acquired or previous owner terminated
                break
            if result != 258:
                raise ctypes.WinError(ctypes.get_last_error())
            report("等待另一個 AirRestore 完成安裝")
        try:
            yield
        finally:
            kernel.ReleaseMutex(handle)
    finally:
        kernel.CloseHandle(handle)


def purge_shared(local):
    shared = local.resolve() / "AirRestore" / "shared"
    with serialized(shared, print):
        if not shared.exists():
            return
        if shared.resolve() != shared:
            raise ValueError("Unexpected shared path")
        for name in ("models", "AirRestoreRuntime"):
            folder = shared / name
            if folder.exists():
                if folder.resolve() != folder:
                    raise ValueError("Unexpected shared folder")
                shutil.rmtree(folder)
        # Pre-release builds left a zero-byte lock. Windows refuses deletion
        # while an old process still holds it. Preserve unrelated files.
        lock = shared / "setup.lock"
        if lock.is_file() and not lock.is_symlink() and lock.stat().st_size == 0:
            lock.unlink()
        for folder in (shared, shared.parent):
            if not any(folder.iterdir()):
                folder.rmdir()


def models(folder, sources, report):
    folder.mkdir(parents=True, exist_ok=True)
    reused = True
    for name, (sha, url) in MODELS.items():
        target = folder / name
        if target.is_file() and digest(target) == sha:
            continue
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            stage = Path(tmp) / name
            for base in sources:
                src = base / name
                try:
                    if src.is_file() and digest(src) == sha:
                        shutil.copyfile(src, stage)
                        if digest(stage) == sha:
                            break
                except OSError:
                    continue
            else:
                reused = False
                report(f"下載並驗證模型  ·  {name}")
                with urllib.request.urlopen(url, timeout=90) as response, stage.open("wb") as out:
                    shutil.copyfileobj(response, out)
                if digest(stage) != sha:
                    raise ValueError(f"Model SHA-256 mismatch: {name}")
            os.replace(stage, target)
    if reused:
        report("已找到之前下載的模型，略過下載")
    return reused


def desktop(root, edition, report):
    local = Path(os.environ["LOCALAPPDATA"])
    shared = local / "AirRestore" / "shared"
    sources = list(dict.fromkeys(installations(root, local)))
    with serialized(shared, report):
        reused = models(shared / "models", sources + [Path.home() / ".airrestore"], report)
        if reused:
            time.sleep(1.2)  # Allow the desktop card to display the result.
        os.environ["AIRRESTORE_DESKTOP_MODELS"] = str(shared / "models")
        return provision(shared, edition, report, sources=sources)


def provision(root, edition, report=print, *, sources=()):
    deps = dependency_list(edition)
    key = hashlib.sha256(json.dumps(deps, sort_keys=True).encode()).hexdigest()[:20]
    runtime = root / "AirRestoreRuntime"
    ready = runtime / key
    check_start = time.monotonic()

    def checking(index, total):
        fraction = index/total
        report(f"核對檔案  ·  SHA-256   {index}/{total}", fraction,
               (time.monotonic()-check_start)*(1/fraction-1))

    if ready.exists():
        report("正在核對執行套件 SHA-256  ·  Checking runtime")
    pin = TREES.get(key)
    if integrity.verified(ready, pinned=pin, progress=checking):
        return ready
    if ready.exists():
        report("執行套件損毀，正在修復  ·  Repairing runtime")
    runtime.mkdir(exist_ok=True)
    if pin:
        for source in sources:
            previous = source / "AirRestoreRuntime" / key
            if not previous.is_dir():
                continue
            report("核對舊版執行套件  ·  SHA-256")
            if integrity.verified(previous, pinned=pin, progress=checking):
                report("沿用已驗證的執行套件  ·  PyTorch")
                with tempfile.TemporaryDirectory(dir=runtime) as tmp:
                    stage = Path(tmp) / "packages"
                    shutil.copytree(previous, stage)
                    if integrity.verified(stage, pinned=pin):
                        integrity.activate(stage, ready, pin)
                        return ready
    cache = runtime / "download"
    print(f"Preparing {edition} runtime ({sum(x['size'] for x in deps.values())/1e6:.0f} MB). "
          "Restart to resume if interrupted.", flush=True)
    if edition == "GPU":
        print("PyTorch CUDA build. NVIDIA terms and download details: dependencies.md", flush=True)
    with tempfile.TemporaryDirectory(dir=runtime) as tmp:
        folder = Path(tmp) / "packages"
        folder.mkdir()
        total = sum(item["size"] for item in deps.values())
        extracted = {}
        received = 0
        last_refresh = 0
        started = time.monotonic()
        lock = threading.Lock()

        def advance(n):
            nonlocal received, last_refresh
            with lock:
                received += n
                now = time.monotonic()
                if now - last_refresh < .25 and received < total:
                    return
                last_refresh = now
                if received == total:
                    report("核對下載套件  ·  Checking SHA-256")
                    return
                eta = (now-started)*(total-received)/received if received > 0 else None
                report(f"下載及核對套件  ·  Downloading {received/1e6:.0f}/{total/1e6:.0f} MB",
                       received/total, eta)

        def install(pair):
            name, item = pair
            wheel = fetch(cache, item, advance)
            if item["size"] < 100 << 20:
                unpack(wheel, folder, extracted=extracted)
                return
            size = done = 0
            last = begin = time.monotonic()

            def extract_progress(n, length=None):
                nonlocal size, done, last
                with lock:
                    done += n
                    now = time.monotonic()
                    if length is not None:
                        size = length
                    elif now-last < .2 and done < size:
                        return
                    last = now
                    eta = (now-begin)*(size-done)/done if done else None
                    report(f"解壓縮  ·  Extracting {name.split('==')[0]}  {done/1e6:.0f}/{size/1e6:.0f} MB",
                           done/max(1, size), eta)
            unpack(wheel, folder, extract_progress, extracted)
            with lock:
                if received < total:
                    report(f"下載其餘套件  ·  Downloading {received/1e6:.0f}/{total/1e6:.0f} MB",
                           received/total)

        report(f"準備 {edition} 套件  ·  Downloading {total/1e6:.0f} MB")
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            for _ in pool.map(install, sorted(deps.items(), key=lambda p: -p[1]["size"])):
                pass
        report("核對已安裝檔案 SHA-256  ·  Verifying files")
        check_start = time.monotonic()
        actual = integrity.tree_digest(folder, checking, extracted=extracted)
        if pin and actual != pin:
            raise ValueError("Unexpected runtime SHA-256")
        integrity.activate(folder, ready, actual)
    # Retain common wheels across editions but avoid duplicating large Torch archives.
    for name, item in deps.items():
        if name.startswith("torch=="):
            (cache / (item["sha256"] + ".whl")).unlink(missing_ok=True)
    return ready


if __name__ == "__main__":
    if sys.argv[1:] == ["--purge-shared"]:
        purge_shared(Path(os.environ["LOCALAPPDATA"]))
    else:
        print("Use start.py to launch AirRestore.")
