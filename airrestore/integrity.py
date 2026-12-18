"""SHA-256 checks for ready-to-run packages. No third-party imports before verification."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import stat
import tempfile


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def tree_digest(root):
    """Hash sorted relative paths and contents, including unexpected new files."""
    h = hashlib.sha256()
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Invalid package directory")
    files, remaining = [], [root]
    while remaining:
        with os.scandir(remaining.pop()) as entries:
            for item in entries:
                info = item.stat(follow_symlinks=False)
                if item.is_symlink() or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                    raise ValueError("Linked package member")
                if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                    raise ValueError("Unexpected package member")
                (remaining if item.is_dir() else files).append(Path(item.path))
    if not files:
        raise ValueError("Empty package directory")
    files.sort(key=lambda p: p.relative_to(root).as_posix())
    # Keep the digest deterministic while overlapping many small Windows reads.
    with ThreadPoolExecutor(max_workers=12) as pool:
        for path, sha in zip(files, pool.map(digest, files)):
            h.update(path.relative_to(root).as_posix().encode("utf8") + b"\0")
            h.update(bytes.fromhex(sha))
    return h.hexdigest()


def verified(folder, pinned=None):
    try:
        expected = pinned or folder.with_name(folder.name + ".sha256").read_text("ascii").strip()
        return tree_digest(folder) == expected
    except (OSError, ValueError):
        return False


def activate(stage, target, expected):
    """Keep the previous folder until the replacement has passed verification."""
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        old = Path(tmp)/"old"
        marker = Path(tmp)/"sha256"
        marker.write_text(expected, encoding="ascii")
        if target.exists():
            target.rename(old)
        try:
            stage.rename(target)
            os.replace(marker, target.with_name(target.name + ".sha256"))
        except OSError:
            if target.exists():
                target.rename(stage)
            if old.exists():
                old.rename(target)
            raise
