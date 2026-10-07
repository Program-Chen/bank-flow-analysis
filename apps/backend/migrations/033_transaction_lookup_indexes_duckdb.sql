CREATE INDEX IF NOT EXISTS idx_transactions_project_card_date
ON transactions(project_id, card_number, transaction_date);

CREATE INDEX IF NOT EXISTS idx_transactions_project_counterparty_card
ON transactions(project_id, counterparty_card_number, counterparty_name);

CREATE INDEX IF NOT EXISTS idx_transactions_project_source_file
ON transactions(project_id, source_file_id);
