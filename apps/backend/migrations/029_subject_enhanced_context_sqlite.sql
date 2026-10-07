CREATE TABLE IF NOT EXISTS subject_enhanced_profiles (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    profile_version INTEGER NOT NULL,
    subject_type TEXT NOT NULL,
    legal_status_tags_json TEXT NOT NULL DEFAULT '[]',
    legal_status_confidence REAL,
    legal_status_verification TEXT NOT NULL DEFAULT 'pending',
    organization_id TEXT,
    organization_type TEXT,
    organization_ownership_type TEXT,
    position_name TEXT,
    position_level TEXT,
    appointment_source TEXT,
    role_start_date TEXT,
    role_end_date TEXT,
    public_duty_status TEXT,
    public_duty_confidence REAL,
    related_person_ids_json TEXT NOT NULL DEFAULT '[]',
    controlled_account_ids_json TEXT NOT NULL DEFAULT '[]',
    controlled_company_ids_json TEXT NOT NULL DEFAULT '[]',
    information_source_ids_json TEXT NOT NULL DEFAULT '[]',
    verification_status TEXT NOT NULL DEFAULT 'pending',
    information_nature TEXT NOT NULL DEFAULT 'case_assessment',
    is_active INTEGER NOT NULL DEFAULT 1,
    verified_by TEXT,
    verified_at TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, person_id, profile_version),
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(person_id) REFERENCES project_people(id)
);

CREATE INDEX IF NOT EXISTS idx_subject_profiles_current
ON subject_enhanced_profiles(project_id, person_id, is_active, profile_version DESC);

CREATE TABLE IF NOT EXISTS subject_authority_periods (
    id TEXT PRIMARY KEY,
    profile_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    authority_tag TEXT NOT NULL,
    valid_from TEXT,
    valid_to TEXT,
    confidence REAL,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    information_nature TEXT NOT NULL DEFAULT 'case_assessment',
    source_id TEXT,
    source_text TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(profile_id) REFERENCES subject_enhanced_profiles(id)
);

CREATE INDEX IF NOT EXISTS idx_subject_authority_effective
ON subject_authority_periods(project_id, person_id, authority_tag, valid_from, valid_to);

CREATE TABLE IF NOT EXISTS subject_resource_control_periods (
    id TEXT PRIMARY KEY,
    profile_id TEXT NOT NULL,
    project_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    resource_tag TEXT NOT NULL,
    valid_from TEXT,
    valid_to TEXT,
    confidence REAL,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    information_nature TEXT NOT NULL DEFAULT 'case_assessment',
    source_id TEXT,
    source_text TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(profile_id) REFERENCES subject_enhanced_profiles(id)
);

CREATE INDEX IF NOT EXISTS idx_subject_resource_effective
ON subject_resource_control_periods(project_id, person_id, resource_tag, valid_from, valid_to);

CREATE TABLE IF NOT EXISTS case_duty_events (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    main_subject_id TEXT NOT NULL,
    profile_id TEXT,
    event_type TEXT NOT NULL,
    event_name TEXT NOT NULL,
    event_date TEXT,
    event_end_date TEXT,
    organization_id TEXT,
    project_name TEXT,
    counterparty_ids_json TEXT NOT NULL DEFAULT '[]',
    related_transaction_ids_json TEXT NOT NULL DEFAULT '[]',
    contract_id TEXT,
    acceptance_reference TEXT,
    source_document_ids_json TEXT NOT NULL DEFAULT '[]',
    normal_explanations_json TEXT NOT NULL DEFAULT '[]',
    verification_status TEXT NOT NULL DEFAULT 'pending',
    confidence REAL,
    information_nature TEXT NOT NULL DEFAULT 'case_assessment',
    source_text TEXT,
    created_by TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(main_subject_id) REFERENCES project_people(id)
);

CREATE INDEX IF NOT EXISTS idx_case_duty_events_subject_date
ON case_duty_events(project_id, main_subject_id, event_date, event_end_date);

CREATE TABLE IF NOT EXISTS special_fund_context_extensions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    fund_program_name TEXT NOT NULL,
    fund_type TEXT NOT NULL,
    fund_source TEXT,
    fund_purpose TEXT,
    restricted_use TEXT,
    allocation_batch_id TEXT,
    allocation_amount REAL,
    allocation_date TEXT,
    disbursement_account_id TEXT,
    receiving_account_id TEXT,
    beneficiary_person_id TEXT,
    beneficiary_company_id TEXT,
    approved_amount REAL,
    paid_amount REAL,
    payment_date TEXT,
    project_name TEXT,
    reviewer_ids_json TEXT NOT NULL DEFAULT '[]',
    approver_ids_json TEXT NOT NULL DEFAULT '[]',
    handler_ids_json TEXT NOT NULL DEFAULT '[]',
    source_document_ids_json TEXT NOT NULL DEFAULT '[]',
    data_completeness REAL,
    verification_status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(project_id) REFERENCES projects(id)
);

CREATE INDEX IF NOT EXISTS idx_special_fund_context_project
ON special_fund_context_extensions(project_id, fund_type, payment_date);
