CREATE TABLE IF NOT EXISTS account_ownership_exclusions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    owner_entity_type TEXT NOT NULL,
    owner_entity_id TEXT NOT NULL,
    reason TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, account_id, owner_entity_type, owner_entity_id)
);
CREATE INDEX IF NOT EXISTS idx_ownership_exclusions_account ON account_ownership_exclusions(project_id, account_id);
