"""Starter control-total helper."""
def totals(rows):
    return {'count': len(rows), 'credit_cents': sum(r['amount_cents'] for r in rows if r.get('direction') == 'C'), 'debit_cents': sum(r['amount_cents'] for r in rows if r.get('direction') == 'D')}
