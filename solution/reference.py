#!/usr/bin/env python3
"""Multi-volume reconciliation. The original ledger and vouchers are immutable."""
from __future__ import annotations
import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


class Reject(Exception):
    def __init__(self, reason, *details):
        self.reason = reason
        self.details = list(details)


def decode(v, merchant):
    vid = v['volume_id']
    try:
        raw = bytes.fromhex(v['raw_hex'])
    except (KeyError, ValueError, TypeError):
        raise Reject('decode_error', vid)
    if type(v.get('record_width')) is not int or v['record_width'] != 32 or not raw or len(raw) % 32:
        raise Reject('decode_error', vid)
    totals = [0, 0, 0]
    for start in range(0, len(raw), 32):
        row = raw[start:start + 32]
        try:
            name = row[:8].decode('utf-8').rstrip(' ')
        except UnicodeError:
            raise Reject('decode_error', vid)
        if (name != merchant or row[8:9] not in (b'C', b'D') or
                not row[9:17].isdigit() or not row[17:21].isdigit() or
                int(row[17:21]) < 1 or row[21:] != b' ' * 11):
            raise Reject('decode_error', vid)
        totals[0] += 1
        totals[1 if row[8:9] == b'C' else 2] += int(row[9:17])
    return totals


def inspect_volume(volume, merchant):
    vid = volume['volume_id']
    totals = decode(volume, merchant)
    control = volume.get('control')
    if not isinstance(control, dict):
        control = {}
    for field, actual in zip(('count', 'credit_cents', 'debit_cents'), totals):
        if type(control.get(field)) is not int or control[field] != actual:
            raise Reject(vid + ':control_' + field, vid)
    if (type(control.get('opening_cents')) is not int or type(control.get('closing_cents')) is not int
            or control['closing_cents'] != control['opening_cents'] + totals[1] - totals[2]):
        raise Reject(vid + ':closing_balance', vid)
    return totals


def inspect_group(group, index, available):
    ids = group['volume_ids']
    if not ids or len(set(ids)) != len(ids):
        raise Reject('manifest_order', *ids)
    missing = [vid for vid in ids if vid not in available or vid not in index]
    if missing:
        raise Reject('missing_volume', *missing)
    chosen = []
    for vid in ids:
        versions = [v for v in index[vid] if v.get('version') == group['manifest_version']]
        if not versions:
            raise Reject('manifest_version', vid)
        if len({canonical(x) for x in versions}) != 1:
            raise Reject('conflicting_duplicate', vid)
        if versions[0].get('group_id') != group['group_id']:
            raise Reject('wrong_group', vid)
        chosen.append(versions[0])
    numbers = [v.get('seq') for v in chosen]
    if any(type(n) is not int for n in numbers) or numbers != list(range(1, len(ids) + 1)):
        raise Reject('sequence_gap', *numbers)
    totals = [inspect_volume(v, group['merchant_id']) for v in chosen]
    for prev, cur in zip(chosen, chosen[1:]):
        if prev['control']['closing_cents'] != cur['control']['opening_cents']:
            raise Reject('cross_volume_balance', prev['volume_id'], cur['volume_id'])
    for key, column in zip(('count', 'credit', 'debit'), zip(*totals)):
        field = 'expected_' + key + ('' if key == 'count' else '_cents')
        if type(group.get(field)) is not int or group[field] != sum(column):
            raise Reject('group_' + key, sum(column))
    return chosen[-1]['control']['closing_cents']


def reconcile(data):
    by_id = defaultdict(list)
    for vol in data['volumes']:
        by_id[vol['volume_id']].append(vol)
    after = set(data['after_volume_ids'])
    fail, releases = {}, {}
    for g in data['groups']:
        gid = g['group_id']
        try:
            releases[gid] = inspect_group(g, by_id, after)
        except Reject as err:
            fail[gid] = {'group_id': gid, 'status': 'blocked',
                         'reason': err.reason, 'details': err.details}
    # Dependencies are the owner groups of shared records. Propagate to a fixed point.
    while True:
        newly = {}
        for g in data['groups']:
            gid = g['group_id']
            if gid not in fail and set(g.get('depends_on', [])) & fail.keys():
                newly[gid] = {'group_id': gid, 'status': 'blocked', 'reason': 'dependency'}
                del releases[gid]
        if not newly:
            break
        fail.update(newly)
    blocked = []
    for g in data['groups']:
        if g['group_id'] in fail:
            item = fail[g['group_id']]
            if item['reason'] == 'dependency':
                item['details'] = sorted(set(g['depends_on']) & fail.keys())
            blocked.append(item)
    report = data['reported_ledger']
    changes = []
    for gid, new in sorted(releases.items()):
        old = report.get(gid, 0)
        if old != new:
            changes.append({'group_id': gid, 'old_release_cents': old, 'new_release_cents': new,
                            'delta_cents': new - old, 'reason': 'complete_group_reconciliation'})
    return {'schema_version': 'batch-reconcile/v1',
            'before': {'released': report, 'available_volume_ids': sorted(set(data['before_volume_ids']))},
            'after': {'released': releases, 'blocked_groups': blocked, 'available_volume_ids': sorted(after)},
            'adjustments': changes, 'unresolved': blocked, 'reports_preserved': True,
            'reported_ledger': report, 'reported_ledger_sha256': digest(report)}


SCHEMA = """
-- Latest reconciled snapshot and adjustment in integer cents.
CREATE TABLE IF NOT EXISTS group_settlement (
    version TEXT, group_id TEXT, status TEXT NOT NULL, released_cents INTEGER NOT NULL,
    PRIMARY KEY (version, group_id)
);
CREATE TABLE IF NOT EXISTS adjustment (
    group_id TEXT PRIMARY KEY, old_release_cents INTEGER NOT NULL,
    new_release_cents INTEGER NOT NULL, delta_cents INTEGER NOT NULL
);
-- Original evidence and issued vouchers are append-only.
CREATE TABLE IF NOT EXISTS original_report (report_sha256 TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS original_volume (volume_sha256 TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS payout (
    group_id TEXT, manifest_version TEXT, released_cents INTEGER NOT NULL,
    PRIMARY KEY (group_id, manifest_version)
);
"""


def persist(path, data, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.executescript(SCHEMA)
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('DELETE FROM group_settlement')
        conn.execute('DELETE FROM adjustment')
        report = data['reported_ledger']
        conn.execute('INSERT OR IGNORE INTO original_report VALUES (?,?)', (digest(report), canonical(report)))
        for volume in data['volumes']:
            conn.execute('INSERT OR IGNORE INTO original_volume VALUES (?,?)', (digest(volume), canonical(volume)))
        for phase in ('before', 'after'):
            conn.executemany("INSERT INTO group_settlement VALUES (?,?,'released',?)",
                             [(phase, gid, amount) for gid, amount in result[phase]['released'].items()])
        for item in result['unresolved']:
            conn.execute("INSERT INTO group_settlement VALUES ('after',?,'blocked',0)", (item['group_id'],))
        for change in result['adjustments']:
            conn.execute('INSERT INTO adjustment VALUES (:group_id,:old_release_cents,:new_release_cents,:delta_cents)', change)
        for group in data['groups']:
            gid = group['group_id']
            if gid in result['after']['released']:
                amount = result['after']['released'][gid]
                conn.execute('INSERT OR IGNORE INTO payout VALUES (?,?,?)', (gid, group['manifest_version'], amount))


def main():
    ap = argparse.ArgumentParser()
    for key in ('input', 'db', 'output'):
        ap.add_argument('--' + key, required=True, type=Path)
    args = ap.parse_args()
    payload = json.loads(args.input.read_text(encoding='utf-8'))
    result = reconcile(payload)
    persist(args.db, payload, result)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
