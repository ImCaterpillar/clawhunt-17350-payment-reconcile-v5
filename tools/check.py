#!/usr/bin/env python3
from __future__ import annotations
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

def run(command, **kwargs):
    kwargs.setdefault("cwd", ROOT)
    kwargs.setdefault("capture_output", True)
    kwargs.setdefault("text", True)
    kwargs.setdefault("encoding", "utf-8")
    if os.name == "nt" and command and str(command[0]).endswith("solve.sh"):
        command = [sys.executable, str(ROOT / "solution" / "reference.py")] + list(command[1:])
    elif os.name == "nt" and command and command[0] in ("sh", "bash") and len(command) > 1 and str(command[1]).endswith("test.sh"):
        command = [r"D:\Programs\02_开发工具\Git\bin\bash.exe", (ROOT / "tests" / "test.sh").as_posix()] + list(command[2:])
    if os.name == "nt" and "env" in kwargs and "CANDIDATE" in kwargs["env"]:
        kwargs["env"]["CANDIDATE"] = Path(kwargs["env"]["CANDIDATE"]).as_posix()
    return subprocess.run(command, **kwargs)

def main() -> int:
    required = [
        "README.md", "BRIEF.md", "SOURCES.md", "instruction.md", "task.toml",
        "environment/Dockerfile", "environment/starter/main.py",
        "environment/starter/decoder.py", "environment/starter/schema.sql",
        "solution/reference.py", "solution/solve.sh", "tests/grade.py",
        "tests/test.sh", "tests/case.json", "reference/case.json",
        "milestones/dag.json", "milestones/checkpoints.json",
    ]
    for relative in required:
        path = ROOT / relative
        if not path.is_file() or path.stat().st_size == 0:
            raise SystemExit("missing " + relative)
    compiled = run([sys.executable, "-m", "py_compile", str(ROOT / "solution" / "reference.py"), str(ROOT / "tests" / "grade.py"), str(ROOT / "run_tests.py")])
    if compiled.returncode:
        raise SystemExit(compiled.stderr)
    with tempfile.TemporaryDirectory() as directory:
        env = dict(os.environ, CANDIDATE=str(ROOT / "solution" / "solve.sh"), REWARD_DIR=directory)
        tested = run(["bash", "tests/test.sh"], env=env)
        if tested.returncode:
            raise SystemExit(tested.stdout + tested.stderr)
        if (Path(directory) / "reward.txt").read_text() != "1.0\n":
            raise SystemExit("local reward was not 1.0")
    public = json.loads((ROOT / "reference" / "case.json").read_text(encoding="utf-8"))
    malformed = json.loads(json.dumps(public))
    malformed["volumes"][0]["control"]["credit_cents"] = 401
    with tempfile.TemporaryDirectory() as directory:
        directory = Path(directory)
        source = directory / "input.json"
        source.write_text(json.dumps(malformed, ensure_ascii=False), encoding="utf-8")
        output = directory / "output.json"
        database = directory / "ledger.sqlite"
        result = run([str(ROOT / "solution" / "solve.sh"), "--input", str(source), "--db", str(database), "--output", str(output)])
        if result.returncode or not output.is_file():
            raise SystemExit(result.stderr)
        report = json.loads(output.read_text(encoding="utf-8"))
        blocked = report["after"]["blocked_groups"]
        if blocked != [{"group_id": "G-A", "status": "blocked", "reason": "A1:control_credit_cents", "details": ["A1"]}]:
            raise SystemExit("A1 control mutation was not isolated")
        if report["after"]["released"] != {"G-B": 800}:
            raise SystemExit("independent group did not release")
    print(json.dumps({"passed": True, "checks": ["compile", "45_case_grade", "A1_control_isolation"]}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
