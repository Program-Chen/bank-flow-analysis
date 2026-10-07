ALTER TABLE project_analysis_state ADD COLUMN last_error_code TEXT;
ALTER TABLE project_analysis_state ADD COLUMN last_error_message TEXT;
ALTER TABLE project_analysis_state ADD COLUMN refresh_started_at TEXT;

