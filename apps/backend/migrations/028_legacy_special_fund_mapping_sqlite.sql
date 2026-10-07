CREATE TABLE IF NOT EXISTS legacy_special_fund_rule_mapping (
    legacy_rule_id TEXT PRIMARY KEY,
    legacy_rule_name TEXT NOT NULL,
    legacy_algorithm_version TEXT NOT NULL,
    new_detector_id TEXT NOT NULL,
    new_scenario_id TEXT NOT NULL,
    unified_output_type TEXT NOT NULL DEFAULT 'SpecialFundAnomaly',
    preserve_legacy_thresholds INTEGER NOT NULL DEFAULT 1,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT OR IGNORE INTO legacy_special_fund_rule_mapping (
    legacy_rule_id, legacy_rule_name, legacy_algorithm_version,
    new_detector_id, new_scenario_id, unified_output_type,
    preserve_legacy_thresholds, enabled
) VALUES (
    'PUBLIC_COLLECTIVE_FUND_ATTENTION',
    '专项/集体资金关注事项',
    'embedded-public-fund-v1',
    'LEGACY_PUBLIC_FUND_CONTEXT_DETECTOR',
    'SPECIAL_FUND_CONTEXT_ATTENTION',
    'SpecialFundAnomaly',
    1,
    1
);

