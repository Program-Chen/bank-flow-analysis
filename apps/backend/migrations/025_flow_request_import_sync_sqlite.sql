ALTER TABLE flow_request_accounts ADD COLUMN imported_account_number TEXT;
ALTER TABLE flow_request_accounts ADD COLUMN imported_card_number TEXT;
ALTER TABLE flow_request_accounts ADD COLUMN imported_source_file_id TEXT;
ALTER TABLE flow_request_accounts ADD COLUMN imported_source_filename TEXT;
ALTER TABLE flow_request_accounts ADD COLUMN imported_transaction_count INTEGER;
ALTER TABLE flow_request_accounts ADD COLUMN imported_at TEXT;

