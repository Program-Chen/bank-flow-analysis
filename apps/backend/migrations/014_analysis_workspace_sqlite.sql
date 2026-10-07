CREATE TABLE IF NOT EXISTS analysis_saved_filters (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    page_key TEXT NOT NULL,
    filter_name TEXT NOT NULL,
    filter_json TEXT NOT NULL,
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE INDEX IF NOT EXISTS idx_analysis_saved_filters_project
ON analysis_saved_filters(project_id, page_key, created_at);

CREATE TABLE IF NOT EXISTS analysis_snapshots (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    snapshot_name TEXT NOT NULL,
    snapshot_type TEXT NOT NULL,
    scope_json TEXT NOT NULL,
    result_json TEXT NOT NULL,
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE INDEX IF NOT EXISTS idx_analysis_snapshots_project
ON analysis_snapshots(project_id, snapshot_type, created_at);
