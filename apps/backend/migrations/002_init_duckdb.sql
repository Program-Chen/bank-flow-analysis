CREATE TABLE IF NOT EXISTS transactions (
    transaction_id VARCHAR PRIMARY KEY,
    project_id VARCHAR NOT NULL,
    source_file_id VARCHAR NOT NULL,
    source_page INTEGER,
    source_row INTEGER,
    account_name VARCHAR,
    account_number VARCHAR,
    bank_name VARCHAR,
    currency VARCHAR,
    transaction_date DATE,
    transaction_time VARCHAR,
    posting_date DATE,
    income_amount DECIMAL(18,2),
    expense_amount DECIMAL(18,2),
    transaction_amount DECIMAL(18,2),
    debit_credit_flag VARCHAR,
    balance DECIMAL(18,2),
    counterparty_name VARCHAR,
    counterparty_account VARCHAR,
    counterparty_bank VARCHAR,
    transaction_summary VARCHAR,
    transaction_channel VARCHAR,
    transaction_branch VARCHAR,
    voucher_number VARCHAR,
    bank_serial_number VARCHAR,
    original_raw_text VARCHAR,
    original_fields_json VARCHAR,
    normalized_fields_json VARCHAR,
    field_confidence_json VARCHAR,
    extraction_confidence DOUBLE,
    verification_status VARCHAR,
    manually_modified BOOLEAN,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transaction_validation_results (
    id VARCHAR PRIMARY KEY,
    transaction_id VARCHAR NOT NULL,
    project_id VARCHAR NOT NULL,
    rule_code VARCHAR NOT NULL,
    rule_name VARCHAR NOT NULL,
    result_status VARCHAR NOT NULL,
    expected_value VARCHAR,
    actual_value VARCHAR,
    detail_json VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS account_statistics (
    id VARCHAR PRIMARY KEY,
    project_id VARCHAR NOT NULL,
    account_number VARCHAR NOT NULL,
    start_date DATE,
    end_date DATE,
    total_income DECIMAL(18,2),
    total_expense DECIMAL(18,2),
    net_income DECIMAL(18,2),
    transaction_count INTEGER,
    active_days INTEGER,
    max_income DECIMAL(18,2),
    max_expense DECIMAL(18,2),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS counterparty_statistics (
    id VARCHAR PRIMARY KEY,
    project_id VARCHAR NOT NULL,
    account_number VARCHAR,
    counterparty_name VARCHAR,
    counterparty_account VARCHAR,
    transaction_count INTEGER,
    income_amount DECIMAL(18,2),
    expense_amount DECIMAL(18,2),
    net_amount DECIMAL(18,2),
    first_transaction_date DATE,
    last_transaction_date DATE,
    max_transaction_amount DECIMAL(18,2),
    common_summary VARCHAR,
    risk_tags_json VARCHAR,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS risk_clues (
    id VARCHAR PRIMARY KEY,
    project_id VARCHAR NOT NULL,
    rule_code VARCHAR NOT NULL,
    rule_name VARCHAR NOT NULL,
    risk_level VARCHAR NOT NULL,
    confidence DOUBLE,
    involved_accounts_json VARCHAR,
    involved_counterparties_json VARCHAR,
    involved_transactions_json VARCHAR,
    rule_params_json VARCHAR,
    calculation_detail_json VARCHAR,
    review_status VARCHAR DEFAULT 'pending',
    review_conclusion VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS graph_nodes (
    id VARCHAR PRIMARY KEY,
    project_id VARCHAR NOT NULL,
    node_type VARCHAR NOT NULL,
    node_key VARCHAR NOT NULL,
    display_name VARCHAR,
    properties_json VARCHAR,
    risk_level VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS graph_edges (
    id VARCHAR PRIMARY KEY,
    project_id VARCHAR NOT NULL,
    source_node_id VARCHAR NOT NULL,
    target_node_id VARCHAR NOT NULL,
    edge_type VARCHAR NOT NULL,
    amount DECIMAL(18,2),
    transaction_count INTEGER,
    first_date DATE,
    last_date DATE,
    direction VARCHAR,
    properties_json VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS nlp_import_batches (
    id VARCHAR PRIMARY KEY,
    project_id VARCHAR NOT NULL,
    original_text VARCHAR NOT NULL,
    parsed_result_json VARCHAR,
    status VARCHAR NOT NULL DEFAULT 'pending',
    created_by VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS entity_resolution_candidates (
    id VARCHAR PRIMARY KEY,
    project_id VARCHAR NOT NULL,
    entity_type VARCHAR NOT NULL,
    source_entity_json VARCHAR,
    matched_entity_id VARCHAR,
    match_score DOUBLE,
    match_reason_json VARCHAR,
    decision_status VARCHAR NOT NULL DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

