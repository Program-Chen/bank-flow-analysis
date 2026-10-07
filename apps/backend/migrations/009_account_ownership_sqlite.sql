CREATE TABLE IF NOT EXISTS account_ownership_evidence (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    owner_entity_type TEXT NOT NULL,
    owner_entity_id TEXT NOT NULL,
    source_file_id TEXT,
    link_type TEXT NOT NULL DEFAULT 'registered_owner',
    confidence REAL NOT NULL DEFAULT 0.9,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    evidence_json TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(account_id) REFERENCES project_accounts(id)
);

CREATE INDEX IF NOT EXISTS idx_account_ownership_evidence_source
ON account_ownership_evidence(project_id, source_file_id, account_id);
