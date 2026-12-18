"""Desktop entry point for the embedded Windows interpreter."""
import os
import sys
from pathlib import Path

from bootstrap import provision


def main(card=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    root = Path(__file__).resolve().parent
    os.chdir(root)
    os.environ.setdefault("OMP_NUM_THREADS", str(min(6, os.cpu_count() or 2)))
    report = card.report if card else print
    runtime = provision(root, (root / "edition.txt").read_text(encoding="ascii").strip(), report)
    report("載入音訊引擎  ·  Loading audio engine")
    sys.path.append(str(runtime))
    from airrestore.server import main as serve
    serve(sys.argv[1:], card=card)


if __name__ == "__main__":
    card = None
    if sys.stdout is None:
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf8")
        os.chdir(Path(__file__).resolve().parent)
        from card import Card
        card = Card()
    try:
        main(card)
    except Exception as exc:
        if card:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"{exc}\n請檢查網路及磁碟空間，再重開續傳。", "AirRestore", 16)
        print(f"AirRestore: {exc}\n請檢查網路與磁碟空間，重新啟動即可重試。 Check the connection and disk space, then restart.",
              file=sys.stderr, flush=True)
        if sys.stdin and sys.stdin.isatty():
            input("Press Enter to close.")
        raise
    finally:
        if card:
            card.close()
