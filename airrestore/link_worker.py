"""Isolated public media extraction. The user's URL only crosses stdin."""
import ipaddress
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
from urllib.parse import urlsplit, parse_qs

LIMIT = 256 << 20
SECONDS = 1200


def validate(url):
    try:
        u = urlsplit(url)
        host = u.hostname or ""
        if (not 0 < len(url) <= 4096 or re.search(r"[\s\\\x00-\x1f\x7f]", url)
                or u.scheme not in ("http", "https") or u.username is not None
                or u.port not in (None, 80, 443) or "%" in host or "." not in host
                or host.rstrip(".").endswith((".local", ".localhost", ".internal"))):
            raise ValueError
        try:
            addr = ipaddress.ip_address(host)
        except ValueError:
            return
        if not addr.is_global or addr.is_multicast:
            raise ValueError
    except (TypeError, ValueError, AttributeError):
        raise ValueError("unsupported") from None


def guard(event, args):
    # Check the actual numeric destination after DNS, including redirects and fragments.
    if event == "socket.connect":
        sock, endpoint = args
        if sock.family not in (socket.AF_INET, socket.AF_INET6):
            raise PermissionError("unsupported")
        ip = ipaddress.ip_address(endpoint[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast or endpoint[1] not in (80, 443):
            raise PermissionError("unsupported")


def classify(message):
    msg = str(message).lower()
    for code, terms in (
        ("privateLink", ("private", "members-only", "subscriber", "premium", "purchase", "payment")),
        ("region", ("country", "region", "geo-restrict", "geographic", "location")),
        ("protectedLink", ("drm", "encrypted", "protectedlink")),
        ("login", ("log in", "login", "sign in", "sign-in", "cookies", "authentication", "age-restricted")),
        ("limit", ("limit exceeded", "too large", "live stream")),
        ("unsupported", ("unsupported", "no video formats", "no suitable", "requested format")),
    ):
        if any(t in msg for t in terms):
            return code
    return "network"


def check(info, *, incomplete=False):
    if info.get("availability") in ("private", "premium_only", "subscriber_only"):
        raise ValueError("private")
    if info.get("availability") == "needs_auth":
        raise ValueError("login")
    if info.get("has_drm") or info.get("hls_aes"):
        raise ValueError("drm")
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise ValueError("live stream")
    if (info.get("duration") or 0) > SECONDS:
        raise ValueError("limit exceeded")


def extract(url, deno, playlist=False):
    validate(url)
    from yt_dlp import YoutubeDL
    from yt_dlp.globals import plugin_dirs
    from yt_dlp.downloader.hls import HlsFD
    from yt_dlp.utils import MaxDownloadsReached

    plugin_dirs.value = []
    original = HlsFD.can_download

    def clear_only(cls, manifest, *args, **kwargs):
        if re.search(r"#EXT-X-(?:SESSION-)?KEY:.*?METHOD=(?!NONE)", manifest, re.I):
            raise ValueError("drm")
        return original(manifest, *args, **kwargs)

    HlsFD.can_download = classmethod(clear_only)
    files = []

    def progress(data):
        if data.get("downloaded_bytes", 0) > LIMIT:
            raise ValueError("too large")
        total = data.get("total_bytes") or data.get("total_bytes_estimate")
        if total and not Path("total").exists():
            Path("total").write_text(str(int(total)), encoding="ascii")
        if data["status"] == "finished":
            files.append(Path(data["filename"]))

    class PublicMedia(YoutubeDL):
        def process_info(self, info):
            check(info)
            if info.get("protocol") not in ("http", "https", "http_dash_segments", "m3u8_native", "m3u8"):
                raise ValueError("unsupported")
            if (info.get("filesize") or 0) > LIMIT:
                raise ValueError("too large")
            # max_downloads can interrupt extract_info before it returns metadata.
            Path("title.txt").write_text(str(info.get("title") or "")[:2048], encoding="utf8")
            return super().process_info(info)

    opts = dict(format="bestaudio/best", outtmpl="track.media", noplaylist=True,
                playlist_items="1", max_downloads=1, lazy_playlist=True, match_filter=check,
                max_filesize=LIMIT, socket_timeout=20, retries=1, fragment_retries=1,
                skip_unavailable_fragments=False, progress_hooks=[progress],
                proxy="", geo_bypass=False, cachedir=False, fixup="never", quiet=True,
                no_warnings=True, noprogress=True, hls_prefer_native=True,
                ffmpeg_location="disabled", js_runtimes={"deno": {"path": deno}} if deno else {},
                remote_components=set(), enable_file_urls=False, allow_unplayable_formats=False)
    if playlist:
        # Metadata only. All media still goes through the original one-track process.
        opts.update(noplaylist=False, extract_flat="in_playlist", playlist_items="1:501",
                    max_downloads=None, match_filter=None)
        with PublicMedia(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            check({k: info.get(k) for k in ("availability", "has_drm", "hls_aes")})
            items = []
            ids = parse_qs(urlsplit(url).query).get("video_ids", [""])[0]
            requested = len([x for x in ids.split(",") if x]) if urlsplit(url).path == "/watch_videos" else 0
            known = info.get("playlist_count")
            total = max(requested, known if isinstance(known, int) else 0)
            unavailable = 0
            seen = 0
            for row in info.get("entries") or ():
                seen += 1
                if seen > 500:
                    raise ValueError("limit exceeded")
                if (not row or row.get("availability") in ("private", "needs_auth", "premium_only", "subscriber_only")
                        or str(row.get("title", "")).lower() in ("[deleted video]", "[private video]")
                        or not (row.get("webpage_url") or row.get("url"))):
                    unavailable += 1
                    continue
                target = row.get("webpage_url") or row.get("url")
                validate(target)
                items.append({"link": target, "name": str(row.get("title") or target)[:180]})
            if not seen and not total:
                raise ValueError("unsupported")
            print(json.dumps(dict(items=items, total=max(total, seen) if total else None,
                                  unavailable=unavailable), ensure_ascii=True))
            return
    with PublicMedia(opts) as ydl:
        try:
            ydl.extract_info(url, download=True)
        except MaxDownloadsReached:
            pass
    if files != [Path("track.media")] or not 0 < files[0].stat().st_size <= LIMIT:
        raise ValueError("unsupported")


if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])
    deno = sys.argv[2]

    def sandbox(event, args):
        guard(event, args)
        if event == "subprocess.Popen":
            # CPython on Windows can leave executable unset and pass a quoted command.
            if deno and (str(args[0]) == deno or (
                    args[0] is None and isinstance(args[1], str)
                    and args[1].startswith(subprocess.list2cmdline([deno]) + " "))):
                return
            raise PermissionError("unsupported")

    sys.addaudithook(sandbox)
    try:
        extract(json.load(sys.stdin), deno, sys.argv[3:] == ["playlist"])
    except Exception as exc:
        print(classify(exc))
        sys.exit(1)
