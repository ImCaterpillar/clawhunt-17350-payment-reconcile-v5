#!/usr/bin/env python3
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "environment" / "starter"))
from fixtures import build

def digest(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(payload).hexdigest()

def main() -> int:
    records = []
    for seed in (17350, 90817):
        data = build(seed)
        input_hash = digest(data)
        with tempfile.TemporaryDirectory(prefix="17350-v5-replay-") as directory:
            directory = Path(directory)
            source = directory / "input.json"
            source.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            outputs = []
            for repeat in (1, 2):
                output = directory / f"output-{repeat}.json"
                database = directory / f"ledger-{repeat}.sqlite"
                launcher = [sys.executable, str(ROOT / "solution" / "reference.py")] if sys.platform.startswith("win") else [str(ROOT / "solution" / "solve.sh")]
                command = launcher + ["--input", str(source), "--db", str(database), "--output", str(output)]
                result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
                if result.returncode:
                    raise SystemExit(result.stderr)
                outputs.append(json.loads(output.read_text(encoding="utf-8")))
            if digest(outputs[0]) != digest(outputs[1]):
                raise SystemExit("same-seed output changed")
            records.append({"seed": seed, "input_sha256": input_hash,
                            "output_sha256": digest(outputs[0]),
                            "released": outputs[0]["after"]["released"],
                            "blocked": len(outputs[0]["unresolved"])})
    report = {"schema": "17350-v5-cold-replay/v1", "runs": records,
              "same_seed_repeated": True,
              "distinct_seed_inputs": len({x["input_sha256"] for x in records}) == 2,
              "distinct_output_digests": len({x["output_sha256"] for x in records}) == 2,
              "network": "not used", "sqlite": "standard library"}
    if not report["distinct_seed_inputs"] or not report["distinct_output_digests"]:
        raise SystemExit("seed replay did not produce distinct business results")
    evidence = ROOT / "evidence"
    evidence.mkdir(exist_ok=True)
    (evidence / "replay-run.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (evidence / "runs.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
