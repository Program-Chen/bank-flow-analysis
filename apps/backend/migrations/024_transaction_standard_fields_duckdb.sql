ALTER TABLE transactions ADD COLUMN IF NOT EXISTS transaction_type VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS counterparty_bank_code VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS operator_name VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS subject_number VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS transaction_code VARCHAR;
