#!/usr/bin/env python3
"""Intentionally faulty starter. It publishes the newest received volume without waiting for a complete group."""
from __future__ import annotations
import argparse, json, sqlite3
from pathlib import Path
from decoder import decode

def legacy(data, available):
    by_group = {}
    for v in data.get('volumes', []):
        if v.get('volume_id') not in available:
            continue
        rows = decode(v.get('raw_hex', ''), int(v.get('record_width', 32)))
        if not rows:
            continue
        by_group.setdefault(v['group_id'], []).append((int(v.get('seq', 0)), int(v.get('control', {}).get('closing_cents', 0))))
    return {gid: max(vals)[1] for gid, vals in by_group.items()}

def run(data):
    before = legacy(data, set(data.get('before_volume_ids', [])))
    after = legacy(data, set(data.get('after_volume_ids', [])))
    return {'before': {'released': before}, 'after': {'released': after}, 'adjustments': [], 'unresolved': [], 'reports_preserved': False, 'reported_ledger': data.get('reported_ledger', {})}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--input', required=True); ap.add_argument('--db', required=True); ap.add_argument('--output', required=True); ns = ap.parse_args()
    d = json.loads(Path(ns.input).read_text(encoding='utf-8')); r = run(d)
    Path(ns.output).parent.mkdir(parents=True, exist_ok=True); Path(ns.output).write_text(json.dumps(r, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    con = sqlite3.connect(ns.db); con.execute('create table if not exists settlement(group_id text primary key, released_cents integer)'); con.executemany('insert or replace into settlement values(?,?)', r['after']['released'].items()); con.commit(); con.close()
if __name__ == '__main__': main()
