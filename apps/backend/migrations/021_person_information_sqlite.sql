ALTER TABLE project_people ADD COLUMN gender TEXT;
ALTER TABLE project_people ADD COLUMN birth_date TEXT;
ALTER TABLE project_people ADD COLUMN nationality TEXT;
ALTER TABLE project_people ADD COLUMN household_address TEXT;
ALTER TABLE project_people ADD COLUMN current_address TEXT;
ALTER TABLE project_people ADD COLUMN work_unit TEXT;
ALTER TABLE project_people ADD COLUMN department TEXT;
ALTER TABLE project_people ADD COLUMN job_title TEXT;
ALTER TABLE project_people ADD COLUMN occupation TEXT;
ALTER TABLE project_people ADD COLUMN is_public_official INTEGER NOT NULL DEFAULT 0;
ALTER TABLE project_people ADD COLUMN annual_income REAL;
ALTER TABLE project_people ADD COLUMN case_role TEXT;
ALTER TABLE project_people ADD COLUMN fund_role TEXT;
ALTER TABLE project_people ADD COLUMN economic_profile TEXT;
ALTER TABLE project_people ADD COLUMN information_attribute TEXT NOT NULL DEFAULT 'fact';
ALTER TABLE project_people ADD COLUMN source_text TEXT;
ALTER TABLE project_people ADD COLUMN updated_at TEXT;

CREATE INDEX IF NOT EXISTS idx_project_people_name
ON project_people(project_id, person_name);

CREATE INDEX IF NOT EXISTS idx_project_people_status
ON project_people(project_id, verification_status);
