"""Manifest helpers for the starter."""
def expected_ids(group):
    return list(group.get('volume_ids', []))
