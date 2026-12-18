"""Desktop entry point for the embedded Windows interpreter."""
import os
import sys
from pathlib import Path

from bootstrap import provision


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
        sys.stderr.reconfigure(errors="replace")
    root = Path(__file__).resolve().parent
    os.chdir(root)
    os.environ.setdefault("OMP_NUM_THREADS", str(min(6, os.cpu_count() or 2)))
    runtime = provision(root, (root / "edition.txt").read_text(encoding="ascii").strip())
    sys.path.append(str(runtime))
    from airrestore.server import main as serve
    serve(sys.argv[1:])


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"AirRestore: {exc}\n請檢查網路與磁碟空間，重新啟動即可重試。 Check the connection and disk space, then restart.",
              file=sys.stderr, flush=True)
        if sys.stdin.isatty():
            input("Press Enter to close.")
        raise
