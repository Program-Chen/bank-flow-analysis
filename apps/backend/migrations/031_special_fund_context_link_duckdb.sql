ALTER TABLE special_fund_anomalies
ADD COLUMN IF NOT EXISTS special_fund_program_id VARCHAR;

ALTER TABLE special_fund_anomalies
ADD COLUMN IF NOT EXISTS special_fund_program_name VARCHAR;

ALTER TABLE special_fund_anomalies
ADD COLUMN IF NOT EXISTS fund_context_confidence DOUBLE DEFAULT 0;

ALTER TABLE special_fund_anomalies
ADD COLUMN IF NOT EXISTS fund_context_reasons_json VARCHAR DEFAULT '[]';

CREATE INDEX IF NOT EXISTS idx_special_fund_anomalies_program
ON special_fund_anomalies(project_id, special_fund_program_id);
