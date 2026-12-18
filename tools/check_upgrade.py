"""Run only in disposable Windows CI virtual machines."""
import hashlib
import os
from pathlib import Path
import sys
import time

if os.environ.get("GITHUB_ACTIONS") != "true" or os.environ.get("AIRRESTORE_RUNNER") != "github-hosted":
    raise SystemExit("Requires a disposable GitHub runner")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def exercise(stage):
    import bootstrap
    root = Path(bootstrap.__file__).parent
    edition = (root / "edition.txt").read_text().strip()
    out = Path.cwd()
    os.environ["AIRRESTORE_HOME"] = str(out / stage)
    os.environ["OMP_NUM_THREADS"] = "2"
    events = []

    def audit(event, args):
        if event in ("socket.connect", "urllib.Request"):
            events.append(event)
            if stage == "upgrade":
                raise RuntimeError("Unexpected upgrade network access")

    sys.addaudithook(audit)
    start = time.monotonic()
    if stage == "upgrade":
        runtime = bootstrap.desktop(root, edition, lambda title, *args: None if args else print(title))
    else:
        runtime = bootstrap.provision(root, edition)
    print(stage, edition, runtime.name, "seconds", round(time.monotonic()-start, 3),
          "network events", len(events), flush=True)
    sys.path.append(str(runtime))
    import numpy as np
    import soundfile as sf
    import torch
    from airrestore import pipeline as p

    print("Torch", torch.__version__)
    assert bool(torch.version.cuda) == (edition == "GPU")
    if stage == "upgrade":
        assert not events
        assert p.OT.parent == Path(os.environ["LOCALAPPDATA"]) / "AirRestore/shared/models"
        p.verify_desktop_models()
    sr = 48000
    source = out / "input.wav"
    if stage == "legacy":
        x = np.random.default_rng(162).normal(0, .05, (2, sr*3))
        freq = np.fft.rfft(x)
        freq[:, 45000:] = 0
        sf.write(source, np.fft.irfft(freq).T, sr, subtype="FLOAT")
    for engine in ("overtone", "apollo"):
        cfg = p.load_config(engine)
        cfg["device"] = "cpu"
        dest = out / (stage + engine + ".wav")
        stats = p.render_file(source, dest, p.DEFAULTS, lambda: p.make_runner(cfg), cfg, use_cache=False)
        print(stage, engine, stats["cutoff_hz"], sha(dest), flush=True)
        assert stats["cutoff_hz"] and sha(dest) != sha(source)
        if stage == "upgrade":
            assert sha(dest) == sha(out / ("legacy" + engine + ".wav"))
            assert not events


def integration(version, edition):
    import subprocess
    run = subprocess.check_call
    pins = {
        "1.6.2-CPU": "5d51d6f5ac1be4a261504f58e82a2acc1db3be71b5478837c1efcfb450139129",
        "1.6.2-GPU": "d4445f12ec0d76caf26d55cde08ccddab6075a1d0fdb6ce35dfd6a9f557b66e6",
        "1.6.1-CPU": "b7a84533a1824fe53789294d5cfae12d1309ae42470b1d91a141c2f8942058a7",
        "1.6.1-GPU": "120d0c7c71631f37c33b82751d2e08b836e895451aeffa062e542115d4c8311a",
        "1.5.0-CPU": "bd93797f53bf9d37088ead3b0d86d3282f9d7f40b98de73fb073e39658fc3b4f",
        "1.5.0-GPU": "6f0ef51f115aa97f06f6c805cfa0853ab54e78380faf3f7d2eddf3b2c8afa32c",
    }
    name = f"AirRestore-{edition}-Setup.exe"
    url = f"https://github.com/yc0935019269cloud-create/AirRestore/releases/download/v{version}/{name}"
    old = Path(os.environ["RUNNER_TEMP"]) / "legacy"
    local = Path(os.environ["LOCALAPPDATA"])
    new = local / "Programs" / f"AirRestore-WebSetup-{edition}-1.6.3"
    shared = local / "AirRestore"
    assert not any(d.exists() for d in (old, shared, new))
    run(["curl.exe", "-fLsS", "--retry", "3", url, "-o", "old.exe"])
    assert sha(Path("old.exe")) == pins[version + "-" + edition]
    flags = ["/VERYSILENT", "/NORESTART", "/SUPPRESSMSGBOXES"]
    setup = flags + ["/NOICONS", "/TASKS=!desktopicon"]
    run([str(Path("old.exe").resolve()), *setup, "/DIR=" + str(old)])
    run([old / "python.exe", "-B", "-X", "utf8", __file__, "legacy"])
    run([sys.executable, "windows/build.py", edition])
    run([Path("dist") / name, *setup])
    run([new / "python.exe", "-B", "-X", "utf8", __file__, "upgrade"])
    run([new / "unins000.exe", *flags, "/PURGESHARED=1"])
    for _ in range(60):
        if not new.exists():
            break
        time.sleep(1)
    assert not new.exists() and not shared.exists(), "Purge residue"
    run([old / "unins000.exe", *flags])
    print("Purge verified: no shared root, setup.lock or installation directory")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        integration(*sys.argv[1:])
    else:
        exercise(sys.argv[1])
