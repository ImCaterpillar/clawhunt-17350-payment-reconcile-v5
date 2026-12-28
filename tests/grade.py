#!/usr/bin/env python3
"""Black-box verifier. Derive expectations from the banking bytes, inspect SQLite read-only."""
from __future__ import annotations
import argparse
from collections import Counter
from contextlib import closing
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile


def compact(obj):
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def checksum(obj):
    return hashlib.sha256(compact(obj).encode('utf-8')).hexdigest()


def exact_int(value, required):
    return type(value) is int and value == required


def volume_facts(vol, owner):
    """Read independent 32-byte rows in one pass, then compare control totals."""
    vid = vol['volume_id']
    malformed = (None, ('decode_error', [vid]))
    if not exact_int(vol.get('record_width'), 32):
        return malformed
    try:
        payload = bytes.fromhex(vol['raw_hex'])
    except (TypeError, ValueError, KeyError):
        return malformed
    if not payload or len(payload) % 32:
        return malformed
    totals = Counter()
    merchant = owner.encode('utf-8').ljust(8, b' ')
    for pos in range(0, len(payload), 32):
        piece = payload[pos:pos+32]
        match = re.fullmatch(rb'([CD])([0-9]{8})([0-9]{4}) {11}', piece[8:])
        if piece[:8] != merchant or match is None or match[3] == b'0000':
            return malformed
        totals[match[1]] += int(match[2])
    aggregate = dict(count=len(payload)//32, credit_cents=totals[b'C'], debit_cents=totals[b'D'])
    ctl = vol.get('control')
    ctl = ctl if isinstance(ctl, dict) else {}
    for name, value in aggregate.items():
        if not exact_int(ctl.get(name), value):
            return None, (vid + ':control_' + name, [vid])
    first, last = ctl.get('opening_cents'), ctl.get('closing_cents')
    if type(first) is not int or type(last) is not int or last-first != totals[b'C']-totals[b'D']:
        return None, (vid + ':closing_balance', [vid])
    return (first, last, aggregate), None


def evaluate(group, data):
    order = group['volume_ids']
    if not order or any(n > 1 for n in Counter(order).values()):
        return None, ('manifest_order', order)
    actual = set(x['volume_id'] for x in data['volumes']).intersection(data['after_volume_ids'])
    missing = [name for name in order if name not in actual]
    if missing:
        return None, ('missing_volume', missing)
    selected = []
    for name in order:
        rows = [obj for obj in data['volumes']
                if obj['volume_id'] == name and obj.get('version') == group['manifest_version']]
        if not rows:
            return None, ('manifest_version', [name])
        if any(compact(obj) != compact(rows[0]) for obj in rows[1:]):
            return None, ('conflicting_duplicate', [name])
        if rows[0].get('group_id') != group['group_id']:
            return None, ('wrong_group', [name])
        selected.append(rows[0])
    seq = [v.get('seq') for v in selected]
    if not all(exact_int(value, i) for i, value in enumerate(seq, 1)):
        return None, ('sequence_gap', seq)
    audit, counts = [], Counter()
    for vol in selected:
        fact, err = volume_facts(vol, group['merchant_id'])
        if err:
            return None, err
        audit.append(fact)
        counts.update(fact[2])
    for i in range(1, len(audit)):
        if audit[i][0] != audit[i-1][1]:
            return None, ('cross_volume_balance', order[i-1:i+1])
    for key in ('count', 'credit_cents', 'debit_cents'):
        if not exact_int(group.get('expected_' + key), counts[key]):
            return None, ('group_' + key.split('_')[0], [counts[key]])
    return audit[-1][1], None


def expected(data):
    groups = {g['group_id']: g for g in data['groups']}
    decisions = {gid: evaluate(group, data) for gid, group in groups.items()}

    def blocked_by(gid):
        if decisions[gid][1]:
            return decisions[gid][1]
        dependencies = set(groups[gid].get('depends_on', []))
        bad = [other for other in dependencies if blocked_by(other)]
        if bad:
            return 'dependency', sorted(bad)

    ok, held = {}, []
    for gid in groups:
        error = blocked_by(gid)
        if error:
            held.append(dict(group_id=gid, reason=error[0], status='blocked', details=error[1]))
        else:
            ok[gid] = decisions[gid][0]
    old = data['reported_ledger']
    adjustments = [dict(group_id=k, old_release_cents=old.get(k, 0), new_release_cents=ok[k],
                        delta_cents=ok[k]-old.get(k, 0), reason='complete_group_reconciliation')
                   for k in sorted(ok) if old.get(k, 0) != ok[k]]
    return dict(schema_version='batch-reconcile/v1', reported_ledger=old, reports_preserved=True,
                before=dict(available_volume_ids=sorted(set(data['before_volume_ids'])), released=old),
                after=dict(available_volume_ids=sorted(set(data['after_volume_ids'])),
                           released=ok, blocked_groups=held),
                reported_ledger_sha256=checksum(old), adjustments=adjustments, unresolved=held)


TABLES = {
    'group_settlement': 'version,group_id,status,released_cents',
    'adjustment': 'group_id,old_release_cents,new_release_cents,delta_cents',
    'original_report': 'report_sha256,payload',
    'original_volume': 'volume_sha256,payload',
    'payout': 'group_id,manifest_version,released_cents',
}


def ledger_state(data, want, history):
    """Build the current and append-only relations without using candidate output."""
    state = {tab: set() for tab in TABLES}
    for tab in ('original_report', 'original_volume', 'payout'):
        state[tab].update(history.get(tab, []))
    for stage in ('before', 'after'):
        for gid, n in want[stage]['released'].items():
            state['group_settlement'].add((stage, gid, 'released', n))
    for item in want['unresolved']:
        state['group_settlement'].add(('after', item['group_id'], 'blocked', 0))
    for row in want['adjustments']:
        state['adjustment'].add(tuple(row[k] for k in TABLES['adjustment'].split(',')))
    for vol in data['volumes']:
        state['original_volume'].add((checksum(vol), compact(vol)))
    state['original_report'].add((checksum(data['reported_ledger']), compact(data['reported_ledger'])))
    for group in data['groups']:
        gid = group['group_id']
        if gid in want['after']['released']:
            state['payout'].add((gid, group['manifest_version'], want['after']['released'][gid]))
    return state


def verify_database(path, state):
    if path.is_symlink() or not path.is_file() or path.stat().st_size == 0:
        raise AssertionError('missing or empty SQLite database')
    try:
        with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=2)) as conn:
            conn.execute('PRAGMA query_only=ON')
            conn.execute('PRAGMA trusted_schema=OFF')
            if conn.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                raise AssertionError('SQLite integrity failure')
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for table, columns in TABLES.items():
                if table not in tables:
                    raise AssertionError('SQLite missing table ' + table)
                rows = conn.execute('SELECT ' + columns + ' FROM ' + table).fetchmany(len(state[table])+1)
                if Counter(compact(row) for row in rows) != Counter(compact(row) for row in state[table]):
                    raise AssertionError('SQLite content mismatch: ' + table)
    except sqlite3.Error as exc:
        raise AssertionError('invalid SQLite contents: ' + str(exc)) from exc


def second_seed():
    # Generate the second fixture independently of the starter and oracle.
    def packet(vid, gid, seq, opening, entries):
        raw = b''.join(name.encode().ljust(8) + side.encode() + ('%08d%04d' % (amount, no)).encode() + b' '*11
                       for name, side, amount, no in entries)
        cr = sum(e[2] for e in entries if e[1] == 'C')
        dr = sum(e[2] for e in entries if e[1] == 'D')
        return dict(group_id=gid, volume_id=vid, seq=seq, version='v1', record_width=32,
                    raw_hex=raw.hex(), control=dict(count=len(entries), opening_cents=opening,
                    closing_cents=opening+cr-dr, credit_cents=cr, debit_cents=dr))

    return dict(seed=90817, schema='batch-reconcile-input/v1', before_volume_ids=['A1','B1'],
                after_volume_ids=['A1','A2','B1'], reported_ledger={'G-A':1308, 'G-B':804},
                groups=[dict(group_id='G-A', merchant_id='甲户', manifest_version='v1',
                             volume_ids=['A1','A2'], expected_count=2, expected_credit_cents=404, expected_debit_cents=204),
                        dict(group_id='G-B', merchant_id='乙户', manifest_version='v1',
                             volume_ids=['B1'], expected_count=2, expected_credit_cents=504, expected_debit_cents=204)],
                volumes=[packet('A1','G-A',1,904,[('甲户','C',404,1)]),
                         packet('A2','G-A',2,1308,[('甲户','D',204,2)]),
                         packet('B1','G-B',1,504,[('乙户','D',204,1),('乙户','C',504,2)])])


def scenarios(data):
    """Each bucket gets a fresh database, except recovery steps that share one."""
    yield 'provided', 'provided', data
    public = json.loads(Path(__file__).with_name('case.json').read_text(encoding='utf-8'))
    yield 'seed_90817', 'alt', second_seed()
    for name in ('missing_entity','unavailable','duplicate_seq','reverse_manifest','swapped_seq','seq_gap',
                 'wrong_version','wrong_group','duplicate_id','empty_order','invalid_direction','bad_utf8',
                 'truncated','bad_width','bad_amount','bad_line','bad_padding','empty_raw','bad_hex',
                 'wrong_merchant','bad_credit','bad_debit','bad_count','bad_closing','absent_control',
                 'same_net','group_credit','group_debit','group_count','broken_chain','conflict',
                 'conflict_reversed','control_conflict','receipt_permuted','old_ledger','dependency',
                 'new_names','same_duplicate'):
        d = deepcopy(public)
        a, b, c = d['volumes']
        group, peer = d['groups']
        if name == 'missing_entity': d['volumes'].remove(b)
        elif name == 'unavailable': d['after_volume_ids'].remove('A2')
        elif name == 'duplicate_seq': b['seq'] = 1
        elif name == 'reverse_manifest': group['volume_ids'].reverse()
        elif name == 'swapped_seq': a['seq'], b['seq'] = 2, 1
        elif name == 'seq_gap': b['seq'] = 3
        elif name == 'wrong_version': b['version'] = 'v0'
        elif name == 'wrong_group': b['group_id'] = 'G-B'
        elif name == 'duplicate_id': group['volume_ids'].append('A2')
        elif name == 'empty_order': group['volume_ids'] = []
        elif name == 'bad_width': a['record_width'] = 31
        elif name == 'truncated': a['raw_hex'] = a['raw_hex'][:-2]
        elif name == 'bad_hex': a['raw_hex'] = 'qz'
        elif name == 'empty_raw': a['raw_hex'] = ''
        elif name == 'wrong_merchant': group['merchant_id'] = '乙户'
        elif name == 'bad_credit': a['control']['credit_cents'] += 1
        elif name == 'bad_debit': b['control']['debit_cents'] = '200'
        elif name == 'bad_count': b['control'].pop('count')
        elif name == 'bad_closing': b['control']['closing_cents'] -= 1
        elif name == 'absent_control': a.pop('control')
        elif name == 'same_net':
            c['control']['credit_cents'] += 1
            c['control']['debit_cents'] += 1
        elif name == 'group_credit': group['expected_credit_cents'] = 401
        elif name == 'group_debit': group['expected_debit_cents'] = 201
        elif name == 'group_count': group['expected_count'] += 1
        elif name == 'broken_chain':
            b['control']['opening_cents'] += 1
            b['control']['closing_cents'] += 1
        elif name in ('conflict', 'conflict_reversed', 'control_conflict', 'same_duplicate'):
            other = deepcopy(a)
            if name.startswith('conflict'):
                other['raw_hex'] = 'ff' + other['raw_hex'][2:]
            elif name == 'control_conflict':
                other['control']['count'] += 1
            d['volumes'].append(other)
            if name == 'conflict_reversed': d['volumes'].reverse()
        elif name == 'receipt_permuted':
            d['volumes'].reverse()
            d['after_volume_ids'] += ['B1']
        elif name == 'old_ledger': d['reported_ledger'] = {'G-A': 1111}
        elif name == 'dependency':
            # A "shared" change in G-A must also hold G-C and G-D, but never G-B.
            a['control']['credit_cents'] += 1
            for suffix, owner in [('D','G-C'), ('C','G-A')]:
                new = 'G-' + suffix
                vid = suffix + '1'
                d['groups'].append(dict(peer, group_id=new, volume_ids=[vid], depends_on=[owner]))
                d['volumes'].append(dict(c, group_id=new, volume_id=vid))
                d['after_volume_ids'].append(vid)
        elif name == 'new_names':
            # An exact eight-byte name, new identifiers and no historical release.
            group.update(merchant_id='新户AB', group_id='G-X', volume_ids=['M1','M2'])
            for i, v in enumerate([a,b], 1):
                v.update(group_id='G-X', volume_id='M'+str(i), raw_hex='新户AB'.encode().hex()+v['raw_hex'][16:])
            d['reported_ledger'].pop('G-A')
            d['before_volume_ids'] = ['B1']
            d['after_volume_ids'] = ['B1', 'M2', 'M1']
        else:
            offset, value = {'invalid_direction': (8, 88), 'bad_utf8': (0, 255),
                             'bad_amount': (9, 43), 'bad_line': (20, 48), 'bad_padding': (31, 49)}[name]
            raw = bytearray.fromhex(a['raw_hex'])
            raw[offset] = value
            a['raw_hex'] = raw.hex()
        yield name, name, d
    partial = deepcopy(public)
    partial['volumes'].pop(1)
    partial['after_volume_ids'].remove('A2')
    yield 'initial_hold', 'repair', partial
    yield 'supplement', 'repair', public
    yield 'repeat_same_db', 'repair', public
    upgraded = deepcopy(public)
    upgraded['groups'][0].update(manifest_version='v2', expected_debit_cents=201)
    for v in deepcopy(public['volumes'][:2]):
        v['version'] = 'v2'
        if v['volume_id'] == 'A2':
            payload = bytearray.fromhex(v['raw_hex'])
            payload[9:17] = b'00000201'
            v['raw_hex'] = payload.hex()
            v['control'].update(debit_cents=201, closing_cents=1099)
        upgraded['volumes'].append(v)
    yield 'upgrade', 'repair', upgraded
    yield 'repeat_upgrade', 'repair', upgraded


def execute(program, data, folder, history):
    folder.mkdir(exist_ok=True)
    inp, db, out = (folder / name for name in ('input.json', 'ledger.sqlite', 'result.json'))
    original = compact(data).encode()
    inp.write_bytes(original)
    out.unlink(missing_ok=True)
    want = expected(data)
    state = ledger_state(data, want, history)
    if program.suffix == '.py':
        command = [sys.executable, str(program)]
    elif program.suffix == '.sh' or not os.access(program, os.X_OK):
        command = ['sh', str(program)]
    else:
        command = [str(program)]
    run = subprocess.run(command + ['--input',str(inp),'--db',str(db),'--output',str(out)],
                         capture_output=True, timeout=15)
    if run.returncode != 0:
        raise AssertionError('candidate returned ' + str(run.returncode))
    if not inp.is_file() or inp.read_bytes() != original:
        raise AssertionError('input was modified')
    if not out.is_file() or out.is_symlink():
        raise AssertionError('missing output')
    try:
        got = json.loads(out.read_text(encoding='utf-8'))
    except (ValueError, UnicodeError) as exc:
        raise AssertionError('malformed JSON output') from exc
    if compact(got) != compact(want):
        if not isinstance(got, dict):
            raise AssertionError('output is not an object')
        for key in ('after','adjustments','unresolved','before','reported_ledger','reports_preserved',
                    'reported_ledger_sha256','schema_version'):
            if compact(got.get(key)) != compact(want[key]):
                raise AssertionError('output mismatch: ' + key)
        raise AssertionError('unexpected output key')
    verify_database(db, state)
    return state


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--program', required=True, type=Path)
    ap.add_argument('--input', required=True, type=Path)
    ap.add_argument('--workdir', type=Path)
    ns = ap.parse_args()
    case, checks = 'setup', []
    try:
        program = ns.program.resolve()
        if not program.is_file():
            raise AssertionError('missing candidate')
        supplied = json.loads(ns.input.read_text(encoding='utf-8'))
        with tempfile.TemporaryDirectory(dir=ns.workdir) as temp:
            history = {}
            for case, group, data in scenarios(supplied):
                state = execute(program, data, Path(temp).resolve()/group, history.get(group, {}))
                history[group] = state
                checks.append(case)
    except AssertionError as exc:
        print(json.dumps(dict(passed=False, reward=0, case=case, error=str(exc), completed=checks)))
        return 1
    except (OSError, subprocess.TimeoutExpired, sqlite3.Error) as exc:
        print(json.dumps(dict(passed=False, reward=None, case=case, environment_error=type(exc).__name__)))
        return 2
    print(json.dumps(dict(passed=True, reward=1, cases=len(checks), completed=checks)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
