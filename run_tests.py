#!/usr/bin/env python3
"""Run the local delivery checks without contacting a platform."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent

def main() -> int:
    for name in ("check.py", "mutate.py", "replay.py"):
        result = subprocess.run([sys.executable, str(ROOT / "tools" / name)], cwd=ROOT)
        if result.returncode:
            return result.returncode
    print("17350 v5 local checks passed")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
