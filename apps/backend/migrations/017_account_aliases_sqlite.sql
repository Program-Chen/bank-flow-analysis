CREATE TABLE IF NOT EXISTS account_number_aliases (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    canonical_number TEXT NOT NULL,
    alias_number TEXT NOT NULL,
    relation_type TEXT NOT NULL DEFAULT 'explicit_card_link',
    confidence REAL NOT NULL DEFAULT 1.0,
    evidence_source_file_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, alias_number),
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE INDEX IF NOT EXISTS idx_account_aliases_canonical
ON account_number_aliases(project_id, canonical_number);
