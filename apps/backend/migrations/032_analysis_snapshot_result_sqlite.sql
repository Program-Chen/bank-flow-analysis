ALTER TABLE analysis_config_snapshots
ADD COLUMN run_status TEXT NOT NULL DEFAULT 'RUNNING';

ALTER TABLE analysis_config_snapshots
ADD COLUMN result_summary_json TEXT NOT NULL DEFAULT '{}';

ALTER TABLE analysis_config_snapshots
ADD COLUMN durations_json TEXT NOT NULL DEFAULT '{}';

ALTER TABLE analysis_config_snapshots
ADD COLUMN completed_at TEXT;
