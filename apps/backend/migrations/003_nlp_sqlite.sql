CREATE TABLE IF NOT EXISTS nlp_import_batches (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    original_text TEXT NOT NULL,
    parsed_result_json TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE INDEX IF NOT EXISTS idx_nlp_batches_project ON nlp_import_batches(project_id, created_at);
