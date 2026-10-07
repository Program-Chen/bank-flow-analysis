ALTER TABLE project_accounts ADD COLUMN card_number TEXT;
ALTER TABLE project_accounts ADD COLUMN account_type_confidence REAL;
ALTER TABLE project_accounts ADD COLUMN account_type_basis TEXT;

CREATE INDEX IF NOT EXISTS idx_project_accounts_card
ON project_accounts(project_id, card_number);
