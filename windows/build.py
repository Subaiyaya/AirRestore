"""Windows x64 build. Use a fresh build folder for each release."""
import argparse
import os
import hashlib
import shutil
import tempfile
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

if __package__:
    from .release import write_checksum
else:
    from release import write_checksum

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / ".release-work" / "installer"
SHA = "99d9af7f1ff20e63c393035513a655392818d66b4d7fc23d658175c1f15e8d76"



def fetch(name, url, digest):
    WORK.mkdir(parents=True, exist_ok=True)
    target = WORK / name
    if not target.exists():
        tmp = target.with_suffix(".partial")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(target)
    with target.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"SHA-256 mismatch for {name}")
    return target


def check_payload(dest, include_lew):
    forbidden = [str(ROOT), str(ROOT).replace(chr(92), "/"), str(Path.home()),
                 str(Path.home()).replace(chr(92), "/"), "file:" + "/"*3, ".release-work"]
    for f in dest.rglob("*"):
        if not f.is_file():
            continue
        if f.suffix in (".dll", ".exe", ".pyd", ".whl", ".pyc") or f.name == "direct_url.json":
            raise ValueError(f"Unexpected bundled runtime: {f.name}")
        if f.suffix.lower() in {".wav", ".flac", ".ogg", ".opus", ".mp3", ".mka", ".aac", ".m4a", ".webm"}:
            raise ValueError("Unexpected audio in installer")
        if f.suffix.lower() in (".bin", ".ckpt", ".safetensors", ".pth", ".pt"):
            if include_lew and f == dest/"apollo-universal.ckpt":
                continue  # fetch() verifies this private-only variant.
            allowed = {"apollo-c68bd80.bin": SHA,
                       "overtone-base.safetensors": "bddbe8fb925fbce7f14025acc6b1fee1a866a19a753e3f6aa68e6af3ffba0ad2"}
            if f.parent != dest or hashlib.sha256(f.read_bytes()).hexdigest() != allowed.get(f.name):
                raise ValueError("Unexpected or corrupt model")
            continue
        data = f.read_bytes().lower()
        for token in forbidden:
            if any(token.lower().encode(enc) in data for enc in ("utf8", "utf-16-le")):
                raise ValueError(f"Local build path in {f.name}")
    if (dest/"apollo-universal.ckpt").exists() != include_lew:
        raise ValueError("Wrong model selection")


def build(edition, prepare):
    if sys.version_info[:2] != (3, 11) or sys.platform != "win32":
        raise RuntimeError("Build with Windows x64 Python 3.11")
    include_lew = os.environ.get("AIRRESTORE_INCLUDE_LEW") == "1"
    label = edition + ("-Lew-Local" if include_lew else "")
    compiler = fetch("tools.zip", "https://api.nuget.org/v3-flatcontainer/tools.innosetup/6.4.3/tools.innosetup.6.4.3.nupkg",
                     "9d67a2b1155ca5bc825475ceb907aa357c5feb42e474cfd5347eddeef5ad92a5")
    weights = fetch("apollo.bin", "https://huggingface.co/JusperLee/Apollo/resolve/c68bd80fdd9c0d93d2f4a833cb154624f660a561/pytorch_model.bin", SHA)
    ot = fetch("overtone-base.safetensors", "https://huggingface.co/mrfakename/overtone/resolve/332819db0abdbb45bfcbf24c2b83fd90cc3891d9/overtone-base.safetensors",
               "bddbe8fb925fbce7f14025acc6b1fee1a866a19a753e3f6aa68e6af3ffba0ad2")
    if include_lew:
        third = fetch("lew.ckpt", "https://github.com/deton24/Lew-s-vocal-enhancer-for-Apollo-by-JusperLee/releases/download/uni/apollo_model_uni.ckpt",
                      "11433256eca90143d32f1108d156ac756fd0201fbc69e5f736def4062fb52186")
    if prepare:
        return
    output = ROOT / "dist"
    if include_lew:
        output /= "private"
    output.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        dest = Path(tmp)/"payload"
        dest.mkdir()
        with zipfile.ZipFile(compiler) as z:
            z.extractall(Path(tmp)/"compiler")
        compiler_path = Path(tmp)/"compiler/tools/ISCC.exe"
        shutil.copyfile(weights, dest/"apollo-c68bd80.bin")
        shutil.copyfile(ot, dest/ot.name)
        if include_lew:
            shutil.copyfile(third, dest/"apollo-universal.ckpt")
        for pattern in ("*.py", "defaults.json", "overtone-base.json", "*_LICENSE.txt",
                        "web/*.html", "web/art/*.png", "web/art/logo-light.svg"):
            for f in (ROOT/"airrestore").glob(pattern):
                target = dest/f.relative_to(ROOT)
                target.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(f, target)
        for file in ("LICENSE", "NOTICE.md", "docs/dependencies.md", "windows/start.py",
                     "windows/card.py", "windows/bootstrap.py", "windows/wheels.json"):
            shutil.copyfile(ROOT/file, dest/("AirRestore-LICENSE.txt" if file=="LICENSE" else Path(file).name))
        (dest/"edition.txt").write_text(edition, encoding="ascii")
        check_payload(dest, include_lew)
        subprocess.run([compiler_path, "/Q", "/DEdition="+label, "/DPayload="+str(dest),
                        "/O"+str(output), ROOT/"windows/AirRestore.iss"], cwd=ROOT, check=True)
    file = output/f"AirRestore-{label}-Setup.exe"
    if include_lew:
        print(file.name, file.stat().st_size, "local only")
    else:
        digest = write_checksum(file, file.with_suffix(".sha256"))
        print(file.name, file.stat().st_size, digest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("edition", choices=["CPU", "GPU"])
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    build(args.edition, args.prepare)

