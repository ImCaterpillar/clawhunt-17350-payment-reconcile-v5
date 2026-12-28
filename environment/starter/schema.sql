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
