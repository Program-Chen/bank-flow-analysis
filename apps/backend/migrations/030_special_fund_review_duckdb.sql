ALTER TABLE special_fund_anomalies
ADD COLUMN IF NOT EXISTS review_status VARCHAR DEFAULT 'pending';

ALTER TABLE special_fund_anomalies
ADD COLUMN IF NOT EXISTS review_conclusion VARCHAR;

ALTER TABLE special_fund_anomalies
ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP;

CREATE INDEX IF NOT EXISTS idx_special_fund_anomalies_review
ON special_fund_anomalies(project_id, review_status);
