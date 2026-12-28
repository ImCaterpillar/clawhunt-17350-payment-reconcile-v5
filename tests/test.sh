#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
exec python3 -I -B - "$here" <<'PY'
import hashlib
import json
import os
import platform
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile

tests = Path(sys.argv[1])
in_container = tests == Path("/tests")
if in_container:
    logs = Path("/logs/verifier")
    program = Path("/task/solution/solve.sh")
else:
    logs = Path(os.environ.get("REWARD_DIR", tests.parent / "evidence" / "local-verifier"))
    program = Path(os.environ.get("CANDIDATE", tests.parent / "environment" / "starter" / "main.py")).resolve()
logs.mkdir(parents=True, exist_ok=True)
reward_file = logs / "reward.txt"
reward_file.unlink(missing_ok=True)
if in_container:
    machine = platform.machine()
    net = sorted(name for _, name in socket.if_nameindex())
    elf_machine = int.from_bytes(Path(sys.executable).read_bytes()[18:20], "little")
    runtime = {"system": platform.system(), "machine": machine, "python": platform.python_version(),
               "elf_machine": elf_machine, "sqlite": sqlite3.sqlite_version, "interfaces": net}
    print(json.dumps(runtime), flush=True)
    if (platform.system(), machine, elf_machine, runtime["python"], net) != ("Linux", "aarch64", 183, "3.12.16", ["lo"]):
        raise SystemExit("Environment mismatch. No score recorded.")
if not program.is_file():
    raise SystemExit("Candidate launcher missing. No score recorded.")
cmd = [sys.executable, "-B", str(tests / "grade.py"), "--program", str(program),
       "--input", str(tests / "case.json")]
print(json.dumps({"command": cmd, "grader_sha256": hashlib.sha256((tests / "grade.py").read_bytes()).hexdigest()}), flush=True)
p = subprocess.run(cmd, stdout=subprocess.PIPE, text=True, timeout=840)
print(p.stdout, end="", flush=True)
if p.returncode not in (0, 1):
    raise SystemExit("Grading environment failed. No score recorded.")
report = json.loads(p.stdout)
score = float(p.returncode == 0)
if report.get("passed") is not (p.returncode == 0) or report.get("reward") != score:
    raise SystemExit("Grader exit and verdict disagree. No score recorded.")
with tempfile.NamedTemporaryFile(dir=logs, mode="w", delete=False) as temp:
    temp.write(f"{score:.1f}\n")
    temp.flush()
    os.fsync(temp.fileno())
os.replace(temp.name, reward_file)
print(f"reward={score:.1f}")
PY
