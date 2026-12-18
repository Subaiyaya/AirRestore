"""Desktop-only URL jobs. The HTTP client cannot supply paths or executable options."""
import json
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
                emit({"stage": "download", "bytes": size})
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
            package = tools.downloader(ROOT)
            ffmpeg = tools.executable(ROOT, "ffmpeg")
            deno = ""
            host = "." + urlsplit(url).hostname.lower().rstrip(".")
            if host.endswith((".youtu.be", ".youtube.com", ".youtube-nocookie.com")):
                deno = tools.executable(ROOT, "deno")
    except Exception as exc:
        raise LinkError("toolError") from exc
    retrieve(url, folder, package, deno, emit)
    emit({"stage": "check"})
    return convert(folder, ffmpeg)


def save(destination, original, result):
    try:
        destination.mkdir(parents=True, exist_ok=True)
        out = Path(tempfile.mkdtemp(prefix=time.strftime("AirRestore-%Y%m%d-%H%M%S-"), dir=destination))
        try:
            shutil.copyfile(original, out/original.name)
            shutil.copyfile(result, out/("AirRestore" + result.suffix))
        except OSError:
            shutil.rmtree(out, ignore_errors=True)
            raise
        return str(out)
    except OSError as exc:
        raise LinkError("saveError") from exc
