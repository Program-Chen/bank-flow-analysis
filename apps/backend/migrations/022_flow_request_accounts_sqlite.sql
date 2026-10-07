CREATE TABLE IF NOT EXISTS flow_request_accounts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    account_number TEXT NOT NULL,
    account_name TEXT,
    bank_name TEXT,
    trace_direction TEXT NOT NULL DEFAULT 'unknown',
    reason TEXT,
    source_transaction_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    note TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, account_number),
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE INDEX IF NOT EXISTS idx_flow_request_accounts_project
ON flow_request_accounts(project_id, status, updated_at);
