"""Desktop entry point for the embedded Windows interpreter."""
import os
import sys
from pathlib import Path

from bootstrap import provision


def main():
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
        print(f"AirRestore: {exc}\nCheck the connection and available disk space, then restart to retry.",
              file=sys.stderr, flush=True)
        if sys.stdin.isatty():
            input("Press Enter to close.")
        raise
