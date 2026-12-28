"""Legacy importer. It slices decoded characters, so non-ASCII names shift the amount."""
def decode(raw_hex: str, width: int):
    text = bytes.fromhex(raw_hex).decode('utf-8', errors='replace')
    rows = []
    for off in range(0, len(text), width):
        row = text[off:off + width]
        if not row.strip():
            continue
        amount, line = row[9:17].strip(), row[17:21].strip()
        rows.append({'merchant': row[0:8].strip(), 'direction': row[8:9],
                     'amount_cents': int(amount) if amount.isdecimal() else 0,
                     'line_no': int(line) if line.isdecimal() else 0})
    return rows
