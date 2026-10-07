CREATE TABLE IF NOT EXISTS analysis_config_snapshots (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    analysis_job_id TEXT,
    analysis_mode TEXT NOT NULL DEFAULT 'DEFAULT_ANALYSIS',
    main_subject_id TEXT,
    scenario_scope TEXT NOT NULL DEFAULT 'ALL_APPLICABLE',
    enable_special_fund_context INTEGER NOT NULL DEFAULT 1,
    enhancement_options_json TEXT NOT NULL DEFAULT '{}',
    feature_flags_json TEXT NOT NULL DEFAULT '{}',
    risk_params_json TEXT NOT NULL DEFAULT '{}',
    config_versions_json TEXT NOT NULL DEFAULT '{}',
    compatibility_source TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE INDEX IF NOT EXISTS idx_analysis_config_snapshots_project
ON analysis_config_snapshots(project_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_analysis_config_snapshots_job
ON analysis_config_snapshots(analysis_job_id);

