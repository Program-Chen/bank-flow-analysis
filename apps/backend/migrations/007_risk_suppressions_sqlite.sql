CREATE TABLE IF NOT EXISTS risk_suppressions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    rule_code TEXT NOT NULL,
    account_key TEXT,
    counterparty_key TEXT,
    reason TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, fingerprint)
);
