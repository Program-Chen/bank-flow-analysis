CREATE TABLE IF NOT EXISTS bank_identifier_entries (
    id TEXT PRIMARY KEY,
    identifier_type TEXT NOT NULL,
    identifier_value TEXT NOT NULL,
    bank_name TEXT NOT NULL,
    branch_name TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.90,
    source_type TEXT NOT NULL DEFAULT 'manual',
    source_project_id TEXT,
    source_file_id TEXT,
    evidence_count INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'active',
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(identifier_type, identifier_value, bank_name, branch_name)
);

CREATE INDEX IF NOT EXISTS idx_bank_identifier_lookup
ON bank_identifier_entries(identifier_type, identifier_value, status);

CREATE INDEX IF NOT EXISTS idx_bank_identifier_bank
ON bank_identifier_entries(bank_name, status);

-- 支付系统行号前三位只能在“开户行号”字段中使用，不能套用到普通银行账号。
INSERT OR IGNORE INTO bank_identifier_entries
(id, identifier_type, identifier_value, bank_name, confidence, source_type, status, notes)
VALUES
('seed-code-102', 'bank_code', '102', '中国工商银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-103', 'bank_code', '103', '中国农业银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-104', 'bank_code', '104', '中国银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-105', 'bank_code', '105', '中国建设银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-201', 'bank_code', '201', '国家开发银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-202', 'bank_code', '202', '中国进出口银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-203', 'bank_code', '203', '中国农业发展银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-301', 'bank_code', '301', '交通银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-302', 'bank_code', '302', '中信银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-303', 'bank_code', '303', '中国光大银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-304', 'bank_code', '304', '华夏银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-305', 'bank_code', '305', '中国民生银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-306', 'bank_code', '306', '广发银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-307', 'bank_code', '307', '平安银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-308', 'bank_code', '308', '招商银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-309', 'bank_code', '309', '兴业银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-310', 'bank_code', '310', '上海浦东发展银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-315', 'bank_code', '315', '恒丰银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-316', 'bank_code', '316', '浙商银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-318', 'bank_code', '318', '渤海银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码'),
('seed-code-403', 'bank_code', '403', '中国邮政储蓄银行', 0.98, 'system_seed', 'active', '支付系统行号银行类别代码');

-- 常见银行卡 BIN 仅用于银行卡号；命中后显示到银行机构级，具体支行仍需材料核对。
INSERT OR IGNORE INTO bank_identifier_entries
(id, identifier_type, identifier_value, bank_name, confidence, source_type, status, notes)
VALUES
('seed-bin-622202', 'card_bin', '622202', '中国工商银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622203', 'card_bin', '622203', '中国工商银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622208', 'card_bin', '622208', '中国工商银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-621226', 'card_bin', '621226', '中国工商银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622848', 'card_bin', '622848', '中国农业银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622845', 'card_bin', '622845', '中国农业银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-621336', 'card_bin', '621336', '中国农业银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-621660', 'card_bin', '621660', '中国银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-621661', 'card_bin', '621661', '中国银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-621700', 'card_bin', '621700', '中国建设银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622700', 'card_bin', '622700', '中国建设银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622260', 'card_bin', '622260', '交通银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622262', 'card_bin', '622262', '交通银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622588', 'card_bin', '622588', '招商银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622575', 'card_bin', '622575', '招商银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-621483', 'card_bin', '621483', '招商银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-621098', 'card_bin', '621098', '中国邮政储蓄银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622188', 'card_bin', '622188', '中国邮政储蓄银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622690', 'card_bin', '622690', '中信银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622666', 'card_bin', '622666', '中国光大银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622630', 'card_bin', '622630', '华夏银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622622', 'card_bin', '622622', '中国民生银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622568', 'card_bin', '622568', '广发银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622155', 'card_bin', '622155', '平安银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622908', 'card_bin', '622908', '兴业银行', 0.90, 'system_seed', 'active', '常见银行卡BIN'),
('seed-bin-622521', 'card_bin', '622521', '上海浦东发展银行', 0.90, 'system_seed', 'active', '常见银行卡BIN');
