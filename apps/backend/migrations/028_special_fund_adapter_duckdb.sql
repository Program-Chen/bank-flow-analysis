CREATE TABLE IF NOT EXISTS special_fund_anomalies (
    id VARCHAR PRIMARY KEY,
    project_id VARCHAR NOT NULL,
    analysis_config_snapshot_id VARCHAR,
    legacy_result_id VARCHAR NOT NULL,
    legacy_rule_id VARCHAR NOT NULL,
    legacy_rule_name VARCHAR NOT NULL,
    legacy_algorithm_version VARCHAR NOT NULL,
    scenario_id VARCHAR NOT NULL,
    anomaly_type VARCHAR NOT NULL,
    title VARCHAR NOT NULL,
    description VARCHAR NOT NULL,
    risk_level VARCHAR NOT NULL,
    confidence DOUBLE,
    total_amount DECIMAL(38,2),
    transaction_count INTEGER,
    involved_accounts_json VARCHAR,
    involved_counterparties_json VARCHAR,
    involved_transactions_json VARCHAR,
    linked_default_rule_ids_json VARCHAR,
    legacy_thresholds_json VARCHAR,
    supporting_facts_json VARCHAR,
    raw_legacy_result_json VARCHAR,
    context_status VARCHAR NOT NULL,
    result_origin VARCHAR NOT NULL DEFAULT 'LEGACY_ADAPTER',
    source_engine VARCHAR NOT NULL DEFAULT 'LEGACY_SPECIAL_FUND_ENGINE',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(project_id, analysis_config_snapshot_id, legacy_result_id)
);

CREATE INDEX IF NOT EXISTS idx_special_fund_anomalies_project
ON special_fund_anomalies(project_id);

CREATE INDEX IF NOT EXISTS idx_special_fund_anomalies_snapshot
ON special_fund_anomalies(analysis_config_snapshot_id);

