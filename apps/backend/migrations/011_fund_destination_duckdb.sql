ALTER TABLE transactions ADD COLUMN IF NOT EXISTS direct_destination_type VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS direct_destination_subtype VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS fund_use_nature VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS final_destination VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS destination_trace_status VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS destination_confidence DOUBLE;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS destination_basis VARCHAR;
ALTER TABLE transactions ADD COLUMN IF NOT EXISTS destination_rule_code VARCHAR;

