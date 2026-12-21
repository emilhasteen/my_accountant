"""Entry point: ``python3 tools/bygg.py <kommando>``. Needs only the stdlib."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from byggloop.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
