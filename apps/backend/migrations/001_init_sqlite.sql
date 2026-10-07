CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'admin',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    project_name TEXT NOT NULL,
    project_code TEXT NOT NULL UNIQUE,
    description TEXT,
    investigation_start_date TEXT,
    investigation_end_date TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS project_people (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    person_name TEXT NOT NULL,
    aliases TEXT,
    id_card_no TEXT,
    phone TEXT,
    role_tag TEXT,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    source_type TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS project_companies (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    company_name TEXT NOT NULL,
    short_name TEXT,
    credit_code TEXT,
    legal_representative TEXT,
    actual_controller TEXT,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    source_type TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS project_accounts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    account_name TEXT,
    account_number TEXT NOT NULL,
    bank_name TEXT,
    account_type TEXT,
    owner_entity_type TEXT,
    owner_entity_id TEXT,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS source_files (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    file_type TEXT NOT NULL,
    file_sha256 TEXT NOT NULL,
    file_size INTEGER NOT NULL,
    page_count INTEGER,
    text_layer_exists INTEGER,
    detected_bank_name TEXT,
    detected_account_name TEXT,
    detected_account_number TEXT,
    import_status TEXT NOT NULL DEFAULT 'registered',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE INDEX IF NOT EXISTS idx_source_files_hash ON source_files(project_id, file_sha256);

CREATE TABLE IF NOT EXISTS template_fingerprints (
    id TEXT PRIMARY KEY,
    bank_name TEXT NOT NULL,
    template_name TEXT NOT NULL,
    template_version TEXT NOT NULL,
    file_type TEXT NOT NULL,
    export_channel TEXT,
    orientation TEXT,
    page_size TEXT,
    text_features_json TEXT,
    header_features_json TEXT,
    layout_features_json TEXT,
    structure_features_json TEXT,
    field_mapping_json TEXT,
    match_threshold REAL NOT NULL DEFAULT 90,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS template_learning_records (
    id TEXT PRIMARY KEY,
    template_id TEXT,
    project_id TEXT,
    source_file_id TEXT,
    field_name TEXT NOT NULL,
    original_value TEXT,
    recognized_value TEXT,
    corrected_value TEXT,
    original_position_json TEXT,
    modified_by TEXT,
    modified_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS review_tasks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    source_file_id TEXT,
    transaction_id TEXT,
    issue_type TEXT NOT NULL,
    issue_detail TEXT,
    confidence REAL,
    status TEXT NOT NULL DEFAULT 'pending',
    assigned_to TEXT,
    reviewed_by TEXT,
    reviewed_at TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE TABLE IF NOT EXISTS operation_logs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    user_id TEXT,
    action_type TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT,
    detail_json TEXT,
    ip_address TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

