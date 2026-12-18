"""Archive only the public candidate list from a fresh Git index."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib
import zipfile


def candidates(root):
    # Separate index. Neither existing local commits nor tracked private files enter this archive.
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["git", "init", "--bare", "-q", tmp], check=True)
        items = subprocess.check_output(
            ["git", "--git-dir", tmp, "--work-tree", str(root),
             "ls-files", "--others", "--exclude-standard", "-z"], cwd=root)
        return [name.decode("utf8") for name in items.split(b"\0") if name]


def audit(root, names):
    paths = {str(root), str(Path.home())}
    targets = {token.lower().encode(enc)
               for p in paths for token in (p, p.replace("\\", "/"), p.replace("\\", "\\\\"))
               for enc in ("utf8", "utf-16-le")}
    for name in names:
        path = root / name
        if ("private" in {part.lower() for part in Path(name).parts} or
                path.is_symlink() or not path.resolve().is_relative_to(root) or
                path.suffix.lower() in {".ckpt",".bin",".safetensors",".mp3",".wav",".flac",".ogg",
                                        ".m4a",".opus",".pyd",".dll",".exe",".whl",".pyc"}):
            raise ValueError(f"Unexpected file {name}")
        data = path.read_bytes().lower()
        if any(tok in data for tok in targets):
            raise ValueError(f"Local path in {name}")
        if path.suffix not in (".mp4", ".gif", ".png", ".wav"):
            # Check notebook cells after decoding JSON escapes.
            if path.suffix == ".ipynb":
                data = "".join("".join(c["source"]) for c in json.loads(path.read_text(encoding="utf8"))["cells"]).lower().encode()
            if re.search(rb"(?i)(?:\b[a-z]:[\\/](?:users|newtest|work|build)[\\/]|file:/{3}|ghp_[a-z0-9]{35,}|github_pat_[a-z0-9_]{35,}|akia[a-z0-9]{16}|begin (?:rsa |ec )?private key)", data):
                raise ValueError(f"Review {name}")


def main():
    root = Path(__file__).resolve().parents[1]
    names = candidates(root)
    audit(root, names)
    version = tomllib.loads((root/"pyproject.toml").read_text(encoding="utf8"))["project"]["version"]
    prefix = f"AirRestore-{version}"
    out = root/"dist"/(prefix+"-source.zip")
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name in names:
            z.write(root/name, prefix+"/"+name)
    with zipfile.ZipFile(out) as z:
        if z.testzip() or any(z.read(prefix+"/"+name)!=(root/name).read_bytes() for name in names):
            raise RuntimeError("Archive verification failed")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    out.with_suffix(".sha256").write_bytes(f"{digest}  {out.name}\n".encode("ascii"))
    print(out.name, len(names), digest)


if __name__ == "__main__":
    main()
