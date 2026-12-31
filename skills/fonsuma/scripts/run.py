"""Runs the fonsuma command that comes with this Skill, without installing anything.

    python3 -IB scripts/run.py --version
"""
from pathlib import Path
import sys

if __name__ == "__main__":
    if sys.version_info < (3, 9):
        raise SystemExit("fonsuma needs Python 3.9 or later.")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from fonsuma.cli import main

    raise SystemExit(main())
