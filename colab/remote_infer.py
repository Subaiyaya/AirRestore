"""Source checkout entry point for offline remote-stage tests."""
import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parents[1] / "airrestore" / "remote_infer.py"), run_name="__main__")
