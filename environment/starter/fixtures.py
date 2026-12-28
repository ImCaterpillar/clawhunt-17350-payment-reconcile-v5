from __future__ import annotations
import json
from pathlib import Path

WIDTH = 32

def pack_row(merchant: str, direction: str, amount_cents: int, line_no: int) -> bytes:
    mb = merchant.encode('utf-8')
    if len(mb) > 8:
        raise ValueError('merchant exceeds 8-byte field')
    return mb.ljust(8, b' ') + direction.encode('ascii') + f'{abs(int(amount_cents)):08d}'.encode('ascii') + f'{int(line_no):04d}'.encode('ascii') + b' ' * (WIDTH - 8 - 1 - 8 - 4)

def volume(volume_id, group_id, seq, opening, records, version='v1'):
    raw = b''.join(pack_row(r['merchant'], r['direction'], r['amount_cents'], r['line_no']) for r in records)
    credit = sum(int(r['amount_cents']) for r in records if r['direction'] == 'C')
    debit = sum(int(r['amount_cents']) for r in records if r['direction'] == 'D')
    closing = opening + credit - debit
    return {
        'volume_id': volume_id, 'group_id': group_id, 'version': version, 'seq': seq,
        'record_width': WIDTH, 'raw_hex': raw.hex(),
        'control': {'count': len(records), 'credit_cents': credit, 'debit_cents': debit, 'opening_cents': opening, 'closing_cents': closing}
    }

def build(seed: int = 17350):
    # Keep the public seed 17350 byte-for-byte compatible with reference/case.json.
    # Other seeds change the synthetic balances and controls so cold replay tests
    # two distinct business inputs instead of only changing metadata.
    delta = 0 if int(seed) == 17350 else (abs(int(seed)) % 17) + 1
    a_open = 900 + delta
    a_credit = 400 + delta
    a_close = a_open + a_credit
    a_debit = 200 + delta
    a2_close = a_close - a_debit
    b_open = 500 + delta
    b_debit = 200 + delta
    b_credit = 500 + delta
    b_close = b_open + b_credit - b_debit
    a1 = volume('A1', 'G-A', 1, a_open, [{'merchant': '甲户', 'direction': 'C', 'amount_cents': a_credit, 'line_no': 1}])
    a2 = volume('A2', 'G-A', 2, a_close, [{'merchant': '甲户', 'direction': 'D', 'amount_cents': a_debit, 'line_no': 2}])
    b1 = volume('B1', 'G-B', 1, b_open, [{'merchant': '乙户', 'direction': 'D', 'amount_cents': b_debit, 'line_no': 1}, {'merchant': '乙户', 'direction': 'C', 'amount_cents': b_credit, 'line_no': 2}])
    return {
        'schema': 'batch-reconcile-input/v1',
        'before_volume_ids': ['A1', 'B1'],
        'after_volume_ids': ['A1', 'A2', 'B1'],
        'groups': [
            {'group_id': 'G-A', 'merchant_id': '甲户', 'manifest_version': 'v1', 'volume_ids': ['A1', 'A2'], 'expected_count': 2, 'expected_credit_cents': a_credit, 'expected_debit_cents': a_debit},
            {'group_id': 'G-B', 'merchant_id': '乙户', 'manifest_version': 'v1', 'volume_ids': ['B1'], 'expected_count': 2, 'expected_credit_cents': b_credit, 'expected_debit_cents': b_debit},
        ],
        'volumes': [a1, a2, b1],
        'reported_ledger': {'G-A': a_close, 'G-B': b_close},
        'seed': seed,
    }

def write(path, seed=17350):
    Path(path).write_text(json.dumps(build(seed), ensure_ascii=False, sort_keys=True, indent=2) + '\n', encoding='utf-8')

if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(); ap.add_argument('path'); ap.add_argument('--seed', type=int, default=17350)
    ns = ap.parse_args(); write(ns.path, ns.seed)
