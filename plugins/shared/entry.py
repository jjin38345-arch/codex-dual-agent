"""Bundled plugin entrypoint."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from core.__main__ import run

if __name__ == "__main__":
    run()
