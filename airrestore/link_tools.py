"""Local, optional downloader tools. No pip, shell, PATH edits or package install scripts."""
from concurrent.futures import ThreadPoolExecutor
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.request
import zipfile

from . import integrity

LOCK = threading.Lock()
PACKAGE_SHA = "85c47a8865695c1b27979d35b796dc8e86e6f7cf13bcb5d0f526a0a3b2dd97a8"
BINARY_SHA = {
    "ffmpeg": "3256173f3f8bffd7df12227c68adf68025edb1832273a9530688a7bb1ed8edec",
    "deno": "0c4af03c7512cd49fb3133539a75d4df13359ea4dc60fbf0029c8303ec061b88",
}
PIN = "2026.12.12"
INITIAL = [
    ("https://files.pythonhosted.org/packages/c8/b0/648ddb4e9c0a03af66f85e363f8034def1ca281c48e73118238e00676299/yt_dlp-2026.12.12-py3-none-any.whl",
     "76b13e5485f34841bf10807be1103bb9d8e0551c0aef9aedbfd0e8eb69d9d974"),
    ("https://files.pythonhosted.org/packages/96/5b/283da7401a1450e3da44781dc95c6877ffb66769094e4cccf2a3f5443a66/yt_dlp_ejs-0.9.0-py3-none-any.whl",
     "26645e3c6ef8cf9fe1ecd99fbbc56c4e2571ee00d0e405bf042b8ceeed55659b")]
FFMPEG = ("https://files.pythonhosted.org/packages/d9/07/73b19acba7237928a8199c5526d9370b842bf51db457c4cbe835d7d2b9cd/imageio_ffmpeg-0.8.2-py3-none-win_amd64.whl",
          "c5d528e1daa9c17c71d7a600c31e1a0983ca739a20dd014159b2b7431b0b1ea7")
DENO = ("https://registry.npmjs.org/@deno/win32-x64/-/win32-x64-2.9.9.tgz",
        base64.b64decode("8SHHdnMa5+71OWTIGf2bcGFVqMkhwTLWW9EFVixL7Js6aMr+oAik9tHbk5aV0Sinwrg4+UnOPSBq9zoF47nnqA==").hex())
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ranges(path, url, size, digest, notify):
    """Parallel, bounded reads only for pinned binaries. Keep a serial CDN fallback."""
    width = 4 << 20

    def read(a):
        b = min(a + width, size)
        req = urllib.request.Request(url, headers={"Range": f"bytes={a}-{b-1}"})
        with urllib.request.urlopen(req, timeout=45) as response:
            if response.headers.get("Content-Range") != f"bytes {a}-{b-1}/{size}":
                raise OSError("range unavailable")
            data = response.read(b-a+1)
            if len(data) != b-a:
                raise OSError("short range")
            if notify:
                notify(a, len(data))
            return data

    h = hashlib.new("sha512" if len(digest) == 128 else "sha256")
    try:
        with ThreadPoolExecutor(max_workers=5) as pool, path.open("wb") as out:
            for data in pool.map(read, range(0, size, width)):
                out.write(data)
                h.update(data)
    except OSError:
        return fetch(path, url, digest)
    if h.hexdigest() != digest:
        raise ValueError("checksum")


def fetch(path, url, digest):
    algorithm = "sha512" if len(digest) == 128 else "sha256"
    h = hashlib.new(algorithm)
    with urllib.request.urlopen(url, timeout=45) as response, path.open("wb") as out:
        while chunk := response.read(1 << 19):
            if out.tell() + len(chunk) > 150 << 20:
                raise ValueError("size")
            h.update(chunk)
            out.write(chunk)
    if h.hexdigest() != digest:
        raise ValueError("checksum")


def metadata(name):
    with urllib.request.urlopen("https://pypi.org/pypi/" + name + "/json", timeout=20) as r:
        data = json.loads(r.read(8 << 20))
    item = next(x for x in data["urls"] if not x["yanked"] and
                x["filename"].endswith("-py3-none-any.whl"))
    if not item["url"].startswith("https://files.pythonhosted.org/packages/"):
        raise ValueError("origin")
    return data["info"], (item["url"], item["digests"]["sha256"])


def version(value):
    if not re.fullmatch(r"\d+(?:\.\d+){2,3}", value):
        raise ValueError("version")
    return tuple(map(int, value.split(".")))


def ejs_version(info):
    for dep in info.get("requires_dist") or ():
        match = re.match(r"yt-dlp-ejs\s*==\s*([\d.]+)", dep)
        if match:
            version(match[1])
            return match[1]
    raise ValueError("No matching yt-dlp-ejs version")


def downloader(root, update=False):
    root.mkdir(parents=True, exist_ok=True)
    active = root / "version"
    try:
        current = active.read_text("ascii").strip() if active.is_file() else PIN
        if version(current) < version(PIN):
            current = PIN
    except (ValueError, OSError):
        print("下載工具的版本紀錄損毀，正在還原預設版。", flush=True)
        current = PIN
    wheels = INITIAL
    target = current
    if update:
        info, wheel = metadata("yt-dlp")
        if version(info["version"]) >= version(current):
            target = info["version"]
            ejs = ejs_version(info)
            wheels = [wheel, metadata("yt-dlp-ejs/" + ejs)[1]]
        elif current != PIN:
            raise ValueError("Refusing earlier yt-dlp release")
    pin = PACKAGE_SHA if target == PIN else None
    if not integrity.verified(root/target, pin):
        if (root/target).exists() or (active.exists() and current == target):
            print("yt-dlp 快取缺少或損毀，正在重新下載並驗證。", flush=True)
        if not update and target != PIN:
            info, wheel = metadata("yt-dlp/" + target)
            ejs = ejs_version(info)
            wheels = [wheel, metadata("yt-dlp-ejs/" + ejs)[1]]
        with tempfile.TemporaryDirectory(dir=root) as temp:
            stage = Path(temp)/"packages"
            for url, sha in wheels:
                path = Path(temp)/"package.whl"
                fetch(path, url, sha)
                with zipfile.ZipFile(path) as z:
                    for member in z.namelist():
                        if any(part in ("..", ".") or ":" in part or "\\" in part
                               for part in member.split("/")) or member.startswith("/"):
                            raise ValueError("wheel path")
                    z.extractall(stage)
            actual = integrity.tree_digest(stage)
            if pin and actual != pin:
                raise ValueError("yt-dlp SHA-256 mismatch")
            subprocess.run([sys.executable, "-I", "-S", "-B", "-c",
                            "import sys;sys.path.insert(0,sys.argv[1]);import yt_dlp,yt_dlp_ejs;"
                            "assert yt_dlp.version.__version__==sys.argv[2]", stage, target],
                           check=True, capture_output=True, timeout=30, creationflags=HIDDEN)
            integrity.activate(stage, root/target, actual)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        marker = Path(temp)/"version"
        marker.write_text(target, encoding="ascii")
        os.replace(marker, active)
    return root/target


def binary_path(root, name):
    spec = FFMPEG if name == "ffmpeg" else DENO
    return root / (name + "-" + spec[1][:12] + ".exe")


BINARY_SIZE = {"ffmpeg": 38893844, "deno": 44047069}


def executable(root, name, notify=None):
    if sys.platform != "win32":
        exe = shutil.which(name)
        if not exe:
            raise FileNotFoundError(name)
        return Path(exe)
    root.mkdir(parents=True, exist_ok=True)
    spec = FFMPEG if name == "ffmpeg" else DENO
    target = binary_path(root, name)
    if target.is_symlink() or not target.is_file() or integrity.digest(target) != BINARY_SHA[name]:
        if target.exists():
            print(f"{name} 快取損毀，正在重新下載並核對 SHA-256。", flush=True)
        with tempfile.TemporaryDirectory(dir=root) as temp:
            archive = Path(temp)/"download"
            if notify:
                ranges(archive, spec[0], BINARY_SIZE[name], spec[1], notify)
            else:
                fetch(archive, *spec)
            binary = Path(temp)/"binary"
            with binary.open("wb") as out:
                if name == "ffmpeg":
                    with zipfile.ZipFile(archive) as z:
                        member, = [n for n in z.namelist() if n.endswith(".exe") and "ffmpeg" in n]
                        with z.open(member) as src:
                            shutil.copyfileobj(src, out)
                else:
                    with tarfile.open(archive, "r:gz") as z:
                        with z.extractfile("package/deno.exe") as src:
                            shutil.copyfileobj(src, out)
            if integrity.digest(binary) != BINARY_SHA[name]:
                raise ValueError("Executable SHA-256 mismatch")
            os.replace(binary, target)
    return target


def verify_cached(root):
    """Unused tools require no network. A failed repair must not block local WAVs."""
    if not root.is_dir():
        return
    with LOCK:
        checks = []
        if (root/"version").exists() or (root/PIN).exists():
            checks.append(("yt-dlp", lambda: downloader(root)))
        if sys.platform == "win32":
            for name in BINARY_SHA:
                if binary_path(root, name).exists() or binary_path(root, name).is_symlink():
                    checks.append((name, lambda name=name: executable(root, name)))
        for name, check in checks:
            try:
                check()
            except Exception:
                print(f"{name} 修復失敗。請檢查網路和磁碟空間後重試，本機檔案仍可使用。", flush=True)
