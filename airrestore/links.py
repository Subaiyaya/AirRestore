"""Desktop-only URL jobs. The HTTP client cannot supply paths or executable options."""
from concurrent.futures import ThreadPoolExecutor, wait
import json
import re
import secrets
import threading
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

import soundfile as sf

from . import link_tools as tools, link_worker, pipeline

ROOT = pipeline.HOME / "link-tools"
OUTPUT = Path(os.environ.get("AIRRESTORE_OUTPUT", Path.home() / "Downloads" / "AirRestore"))


class ClientDisconnected(ConnectionError):
    """The local response stream closed, independent of upstream tool failures."""


class LinkError(Exception):
    pass


def choose_folder():
    global OUTPUT
    if sys.platform == "win32":
        # Embedded CPython ships without Tk. No user text is interpolated here.
        cmd = ("Add-Type -AssemblyName System.Windows.Forms; "
               "$f=New-Object System.Windows.Forms.FolderBrowserDialog; "
               "$f.Description='AirRestore'; if($f.ShowDialog() -eq 'OK'){"
               "[Console]::OutputEncoding=[Text.Encoding]::UTF8; [Console]::Write($f.SelectedPath)}")
        exe = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        selected = subprocess.check_output([exe, "-NoProfile", "-STA", "-Command", cmd],
                                           creationflags=tools.HIDDEN).decode("utf-8-sig")
    else:
        from tkinter import filedialog
        selected = filedialog.askdirectory()
    if selected and Path(selected).is_dir():
        OUTPUT = Path(selected)
    return str(OUTPUT)


def retrieve(url, folder, packages, deno, emit):
    with subprocess.Popen([sys.executable, "-I", "-S", "-B", Path(link_worker.__file__).resolve(),
                           packages, deno], cwd=folder, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, creationflags=tools.HIDDEN,
                          env=dict(os.environ, DENO_NO_UPDATE_CHECK="1", DENO_DIR=str(folder/"deno"),
                                   YTDLP_NO_PLUGINS="1")) as proc:
        try:
            proc.stdin.write(json.dumps(url).encode("ascii"))
            proc.stdin.close()
            deadline = time.monotonic() + 600
            while proc.poll() is None:
                if time.monotonic() > deadline:
                    raise LinkError("network")
                try:
                    size = sum(f.stat().st_size for f in folder.glob("track.media*") if f.is_file())
                except FileNotFoundError:
                    continue  # fragment was renamed during the poll
                if size > link_worker.LIMIT:
                    raise LinkError("limit")
                try:
                    total = int((folder/"total").read_text("ascii"))
                except (OSError, ValueError):
                    total = 0
                emit({"stage": "download", "bytes": size, "total": total})
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
            if proc.returncode:
                code = proc.stdout.read(256).decode("ascii", "ignore").strip()
                raise LinkError(code if code in {"login", "region", "privateLink", "protectedLink",
                                                 "limit", "unsupported"} else "network")
        finally:
            if proc.poll() is None:
                proc.kill()


def convert(folder, ffmpeg):
    # Keep the original audio bitstream. Do not let a remote payload act as a playlist.
    original, source = folder/"original.mka", folder/"input.wav"
    cmd = [ffmpeg, "-v", "error", "-nostdin", "-protocol_whitelist", "file",
           "-format_whitelist", "mov,matroska,webm,mp3,aac,ogg,flac,wav,mpegts,mpeg,asf,aiff,flv",
           "-i", folder/"track.media", "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
           "-c:a", "copy", original, "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
           "-af", "aformat=channel_layouts=mono|stereo", "-t", str(link_worker.SECONDS + 1),
           "-fs", str(256 << 20), "-c:a", "pcm_f32le", source]
    try:
        subprocess.run(cmd, capture_output=True, creationflags=tools.HIDDEN, check=True, timeout=120)
        info = sf.info(source)
        if (source.stat().st_size >= 256 << 20 or info.duration > link_worker.SECONDS
                or not 32000 <= info.samplerate <= 96000):
            raise LinkError("limit")
    except (subprocess.SubprocessError, sf.LibsndfileError) as exc:
        raise LinkError("decodeLink") from exc
    return source, original


def prepare(url, folder, emit):
    try:
        link_worker.validate(url)
    except ValueError:
        raise LinkError("unsupported") from None
    emit({"stage": "tools"})
    try:
        with tools.LOCK:
            host = "." + urlsplit(url).hostname.lower().rstrip(".")
            names = ["ffmpeg"]
            if host.endswith((".youtu.be", ".youtube.com", ".youtube-nocookie.com")):
                names.append("deno")
            pending = [n for n in names if not tools.binary_path(ROOT, n).exists()]
            total = sum(tools.BINARY_SIZE[n] for n in pending)
            amounts = {}
            mutex = threading.Lock()

            def progress(name, offset, size):
                with mutex:
                    amounts[name, offset] = size

            with ThreadPoolExecutor(max_workers=3) as pool:
                pkg = pool.submit(tools.downloader, ROOT)
                jobs = {n: pool.submit(tools.executable, ROOT, n,
                        lambda a, b, n=n: progress(n, a, b)) for n in names}
                while wait([pkg, *jobs.values()], timeout=1).not_done:
                    with mutex:
                        received = sum(amounts.values())
                    emit({"stage": "tools", "bytes": received, "total": total,
                          "pending": [n for n, job in jobs.items() if not job.done()] +
                                     ([] if pkg.done() else ["yt-dlp"])})
                package = pkg.result()
                ffmpeg = jobs["ffmpeg"].result()
                deno = jobs["deno"].result() if "deno" in jobs else ""
    except ClientDisconnected:
        raise
    except Exception as exc:
        raise LinkError("toolError") from exc
    retrieve(url, folder, package, deno, emit)
    emit({"stage": "check"})
    emit({"stage": "decode"})
    return convert(folder, ffmpeg)


def media_title(folder):
    path = folder / "title.txt"
    return path.read_text(encoding="utf8").strip() if path.is_file() else ""


def output_name(title, ext, suffix=False, used=(), limit=180):
    """Keep Unicode intact and bound both UTF-8 bytes and Windows UTF-16 units."""
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]+', "_", title).strip().rstrip(". ")
    stem = stem or "AirRestore"
    if re.match(r"^(?:CON|AUX|PRN|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]) *(?:\.|$)", stem, re.I):
        stem = "_" + stem
    taken = {name.casefold() for name in used}
    number = 1
    while True:
        tail = ("_AirRestore" if suffix else "") + (f" ({number})" if number > 1 else "") + ext
        if limit < len(tail) + 4:
            raise OSError("output path too long")
        base = stem.encode("utf8")[:limit-len(tail)].decode("utf8", "ignore").rstrip(" .\u200d")
        name = (base or "_") + tail
        if name.casefold() not in taken:
            return name
        number += 1


_save_lock = threading.Lock()


def save(destination, original, result, title="", suffix=False):
    try:
        destination.mkdir(parents=True, exist_ok=True)
        out = Path(tempfile.mkdtemp(prefix=time.strftime("AirRestore-%Y%m%d-%H%M%S-"), dir=destination))
        try:
            if original is not None:
                shutil.copyfile(original, out/original.name)
            with _save_lock:
                used = (p.name for p in destination.glob("AirRestore-*/*")
                        if p.suffix.lower() == result.suffix)
                limit = min(180, 248 - len(str(out).encode("utf-16-le")) // 2)
                name = output_name(title, result.suffix, suffix, used, limit)
                with (out / name).open("xb") as dst, result.open("rb") as src:
                    shutil.copyfileobj(src, dst)
        except OSError:
            shutil.rmtree(out, ignore_errors=True)
            raise
        return str(out), name
    except OSError as exc:
        raise LinkError("saveError") from exc


def playlist(url, *, details=False):
    link_worker.validate(url)
    with tools.LOCK:
        pkg = tools.downloader(ROOT)
    with tempfile.TemporaryDirectory(prefix="airrestore-list-") as folder:
        proc = subprocess.run([sys.executable, "-I", "-S", "-B", Path(link_worker.__file__).resolve(),
                               pkg, "", "playlist"], cwd=folder, input=json.dumps(url).encode("ascii"),
                              capture_output=True, timeout=90, creationflags=tools.HIDDEN,
                              env=dict(os.environ, YTDLP_NO_PLUGINS="1"))
        if proc.returncode:
            raise LinkError(proc.stdout.decode("ascii", "ignore").strip()[:32])
        result = json.loads(proc.stdout)
        return result if details else result["items"]


# Never accept a client-provided filesystem path or shell command.
_outputs = {}
_out_lock = threading.Lock()


def remember(folder):
    key = secrets.token_urlsafe(24)
    with _out_lock:
        if len(_outputs) >= 2048:
            _outputs.pop(next(iter(_outputs)))
        _outputs[key] = Path(folder).resolve()
    return key


def open_saved(key):
    with _out_lock:
        folder = _outputs[key]
    if not folder.is_dir() or folder.resolve() != folder:
        raise ValueError("folder")
    if sys.platform == "win32":
        os.startfile(str(folder))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])
