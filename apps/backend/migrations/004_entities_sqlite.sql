CREATE TABLE IF NOT EXISTS entity_relations (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    subject_type TEXT,
    subject_id TEXT,
    subject_text TEXT NOT NULL,
    relation_type TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    target_text TEXT NOT NULL,
    information_attribute TEXT NOT NULL DEFAULT 'fact',
    confidence REAL,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    source_text TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS entity_merge_history (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    source_entity_id TEXT NOT NULL,
    target_entity_id TEXT NOT NULL,
    source_snapshot_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'merged',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    undone_at TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);
