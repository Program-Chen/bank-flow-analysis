CREATE TABLE IF NOT EXISTS transaction_duplicate_evidence (
    evidence_id VARCHAR PRIMARY KEY,
    project_id VARCHAR NOT NULL,
    canonical_transaction_id VARCHAR NOT NULL,
    source_transaction_id VARCHAR,
    source_file_id VARCHAR NOT NULL,
    source_page INTEGER,
    source_row INTEGER,
    transaction_fingerprint VARCHAR NOT NULL,
    match_basis VARCHAR NOT NULL,
    match_confidence DOUBLE NOT NULL,
    transaction_payload_json VARCHAR NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_duplicate_evidence_project_transaction
ON transaction_duplicate_evidence(project_id, canonical_transaction_id);

CREATE INDEX IF NOT EXISTS idx_duplicate_evidence_project_source_file
ON transaction_duplicate_evidence(project_id, source_file_id);
