ALTER TABLE source_files ADD COLUMN document_type TEXT NOT NULL DEFAULT 'unknown';
ALTER TABLE source_files ADD COLUMN parse_error TEXT;
ALTER TABLE source_files ADD COLUMN parsed_at TEXT;
ALTER TABLE source_files ADD COLUMN applied_template_id TEXT;

CREATE INDEX IF NOT EXISTS idx_source_files_document_status
ON source_files(project_id, document_type, import_status);
