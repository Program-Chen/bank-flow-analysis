ALTER TABLE transactions ADD COLUMN IF NOT EXISTS card_number VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS account_id_number VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS counterparty_card_number VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS counterparty_id_number VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS original_counterparty_name VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS original_counterparty_account VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS original_counterparty_bank VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS transaction_location VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS terminal_number VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS ip_address VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS mac_address VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS memo1 VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS memo2 VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS weekday_name VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS day_type VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS transaction_category VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS channel_category VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS internal_transfer_status VARCHAR DEFAULT 'external';
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS internal_transfer_reason VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS internal_transfer_confidence DOUBLE;

CREATE INDEX IF NOT EXISTS idx_transactions_project_account_date
ON transactions(project_id, account_number, transaction_date);

CREATE INDEX IF NOT EXISTS idx_transactions_project_counterparty
ON transactions(project_id, counterparty_account, counterparty_name);
