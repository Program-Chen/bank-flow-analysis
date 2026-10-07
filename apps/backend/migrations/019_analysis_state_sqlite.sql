CREATE TABLE IF NOT EXISTS project_analysis_state (
    project_id TEXT PRIMARY KEY,
    data_version INTEGER NOT NULL DEFAULT 0,
    analyzed_version INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'current',
    last_reason TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    analyzed_at TEXT
);
