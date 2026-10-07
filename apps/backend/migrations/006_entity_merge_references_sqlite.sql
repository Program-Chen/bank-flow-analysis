CREATE TABLE IF NOT EXISTS entity_merge_reference_notes (
    id TEXT PRIMARY KEY,
    merge_history_id TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
