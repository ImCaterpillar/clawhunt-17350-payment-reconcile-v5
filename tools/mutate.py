#!/usr/bin/env python3
"""Exercise real malformed inputs and assert the reference isolates them."""
from __future__ import annotations
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

def solver_cmd():
    if sys.platform.startswith("win"):
        return [sys.executable, str(ROOT / "solution" / "reference.py")]
    return [str(ROOT / "solution" / "solve.sh")]

def run(data):
    with tempfile.TemporaryDirectory(prefix="17350-v5-mutation-") as directory:
        directory = Path(directory)
        source, output, database = (directory / name for name in ("input.json", "output.json", "ledger.sqlite"))
        original = json.dumps(data, ensure_ascii=False)
        source.write_text(original, encoding="utf-8")
        result = subprocess.run(solver_cmd() + ["--input", str(source), "--db", str(database), "--output", str(output)], capture_output=True, text=True, encoding="utf-8")
        if result.returncode or source.read_text(encoding="utf-8") != original:
            raise SystemExit("candidate changed or rejected a mutation input")
        return json.loads(output.read_text(encoding="utf-8"))

def main() -> int:
    public = json.loads((ROOT / "reference" / "case.json").read_text(encoding="utf-8"))
    cases = []
    item = deepcopy(public)
    item["volumes"][0]["control"]["credit_cents"] = 401
    cases.append(("control_credit", item, "A1:control_credit_cents", {"G-B": 800}))
    item = deepcopy(public)
    item["volumes"][1]["seq"] = 1
    cases.append(("duplicate_seq", item, "sequence_gap", {"G-B": 800}))
    item = deepcopy(public)
    item["volumes"].remove(item["volumes"][1])
    cases.append(("missing_volume", item, "missing_volume", {"G-B": 800}))
    item = deepcopy(public)
    raw = bytearray.fromhex(item["volumes"][0]["raw_hex"])
    raw[8] = ord("X")
    item["volumes"][0]["raw_hex"] = raw.hex()
    cases.append(("invalid_direction", item, "decode_error", {"G-B": 800}))
    item = deepcopy(public)
    item["groups"][0]["volume_ids"] = list(reversed(item["groups"][0]["volume_ids"]))
    cases.append(("reverse_manifest", item, "sequence_gap", {"G-B": 800}))
    item = deepcopy(public)
    raw = bytearray.fromhex(item["volumes"][0]["raw_hex"])
    raw[0] = 0xff
    item["volumes"][0]["raw_hex"] = raw.hex()
    cases.append(("invalid_utf8", item, "decode_error", {"G-B": 800}))
    item = deepcopy(public)
    item["volumes"][0]["raw_hex"] = item["volumes"][0]["raw_hex"][:-2]
    cases.append(("truncated_bytes", item, "decode_error", {"G-B": 800}))
    item = deepcopy(public)
    duplicate = deepcopy(item["volumes"][1])
    duplicate["control"]["debit_cents"] = 201
    item["volumes"].append(duplicate)
    cases.append(("conflicting_duplicate", item, "conflicting_duplicate", {"G-B": 800}))
    events = []
    for name, data, reason, release in cases:
        report = run(data)
        blocked = report["unresolved"]
        if len(blocked) != 1 or blocked[0]["group_id"] != "G-A" or blocked[0]["reason"] != reason or report["after"]["released"] != release:
            raise SystemExit("mutation escaped: " + name)
        events.append({"name": name, "blocked_reason": reason, "independent_release": release})
    evidence = ROOT / "evidence"
    evidence.mkdir(exist_ok=True)
    report = {"schema": "17350-v5-mutations/v1", "passed": True, "mutations": events}
    (evidence / "mutations.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (evidence / "mutate-run.json").write_text(json.dumps({"passed": True, "mutations": len(events)}, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"passed": True, "mutations": len(events)}, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
