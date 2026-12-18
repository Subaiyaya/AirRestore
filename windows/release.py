"""Stage only the two reviewed public builds. Never include local variants."""
import hashlib
from pathlib import Path
import shutil

PUBLIC = ("AirRestore-CPU-Setup.exe", "AirRestore-GPU-Setup.exe")


def write_checksum(path, sidecar):
    if path.name not in PUBLIC or path.is_symlink() or "private" in {
            part.lower() for part in path.resolve().parts}:
        raise ValueError("Expected a public installer")
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    # GNU sha256sum reads the filename literally. Always emit one LF, even on Windows.
    sidecar.write_bytes(f"{digest}  {path.name}\n".encode("ascii"))
    return digest


def stage(dist):
    out = dist / "assets"
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise RuntimeError("Use a fresh staging directory")
    for name in PUBLIC:
        path = dist / name
        if not path.is_file():
            continue
        if path.stat().st_size >= 2**31:
            raise RuntimeError("Installer exceeds GitHub file size limit")
        write_checksum(path, out / (name + ".sha256"))
        shutil.copyfile(path, out / name)


if __name__ == "__main__":
    stage(Path("dist"))
