from app.services.field_mapping_service import (
    build_header_mapping,
    normalize_transaction_time,
    rows_to_transactions,
    transaction_day_labels,
)


def test_build_header_mapping_with_common_bank_headers():
    mapping = build_header_mapping(["交易日期", "贷方发生额", "借方发生额", "余额", "对方户名", "摘要"])

    assert mapping["transaction_date"] == "交易日期"
    assert mapping["income_amount"] == "贷方发生额"
    assert mapping["expense_amount"] == "借方发生额"
    assert mapping["balance"] == "余额"
    assert mapping["counterparty_name"] == "对方户名"


def test_build_header_mapping_with_query_condition_name():
    mapping = build_header_mapping(["本方账号", "姓名(查询条件)", "交易时间", "交易金额"])

    assert mapping["account_name"] == "姓名(查询条件)"
    assert mapping["account_number"] == "本方账号"


def test_separate_transaction_date_is_not_overwritten_by_transaction_time():
    mapping = build_header_mapping(["交易日期", "交易时间", "交易金额"])

    assert mapping["transaction_date"] == "交易日期"
    assert mapping["transaction_time"] == "交易时间"


def test_combined_transaction_time_is_used_as_date_when_no_date_column_exists():
    mapping = build_header_mapping(["交易时间", "交易金额"])

    assert mapping["transaction_date"] == "交易时间"
    assert mapping["transaction_time"] == "交易时间"


def test_agricultural_bank_account_headers_are_mapped():
    mapping = build_header_mapping(["姓名", "核算账号", "产品号", "日志号"])

    assert mapping["account_number"] == "核算账号"
    assert mapping["card_number"] == "产品号"
    assert mapping["bank_serial_number"] == "日志号"


def test_build_header_mapping_with_query_subject_and_feedback_bank():
    mapping = build_header_mapping(["反馈单位", "查询对象名称", "本方账号"])
    assert mapping["bank_name"] == "反馈单位"
    assert mapping["account_name"] == "查询对象名称"


def test_account_number_and_card_number_are_kept_separately():
    mapping = build_header_mapping(["本方账号", "本方卡号", "对方账号", "对方卡号"])
    assert mapping["account_number"] == "本方账号"
    assert mapping["card_number"] == "本方卡号"
    assert mapping["counterparty_account"] == "对方账号"
    assert mapping["counterparty_card_number"] == "对方卡号"


def test_transaction_day_labels_do_not_call_weekends_holidays():
    assert transaction_day_labels("2026-07-11") == ("周六", "周末")
    assert transaction_day_labels("2026-07-13") == ("周一", "工作日")


def test_transaction_time_normalizes_bank_numeric_formats_without_treating_date_as_time():
    assert normalize_transaction_time("131043") == "13:10:43"
    assert normalize_transaction_time("20260701131043") == "13:10:43"
    assert normalize_transaction_time("9:05") == "09:05:00"
    assert normalize_transaction_time("4757") == "00:47:57"
    assert normalize_transaction_time("20240209022660") is None
    assert normalize_transaction_time("20260701") is None


def test_build_header_mapping_with_transaction_counterparty_headers():
    mapping = build_header_mapping(["交易对方名称", "交易对方账号", "交易对方账号开户行"])

    assert mapping["counterparty_name"] == "交易对方名称"
    assert mapping["counterparty_account"] == "交易对方账号"
    assert mapping["counterparty_bank"] == "交易对方账号开户行"


def test_rows_to_transactions_prefers_populated_counterparty_account_column():
    transactions, errors = rows_to_transactions(
        [{
            "交易日期": "2024-05-01", "交易金额": "100", "借贷标志": "进", "余额": "100",
            "交易对方账号": "6222000012345678", "交易对方卡号": "",
        }], project_id="p1", source_file_id="f1"
    )

    assert errors == []
    assert transactions[0].counterparty_account == "6222000012345678"


def test_rows_to_transactions_keeps_source_row_and_amounts():
    transactions, errors = rows_to_transactions(
        [
            {
                "交易日期": "2024-05-01",
                "收入": "100.00",
                "支出": "",
                "余额": "100.00",
                "对方户名": " 王 某 ",
                "摘要": "测试",
                "_source_row": 8,
            }
        ],
        project_id="p1",
        source_file_id="f1",
    )

    assert errors == []
    assert len(transactions) == 1
    assert transactions[0].source_row == 8
    assert str(transactions[0].income_amount) == "100.00"
    assert transactions[0].counterparty_name == "王某"


def test_negative_value_in_income_column_is_moved_to_expense():
    transactions, errors = rows_to_transactions(
        [{"交易日期": "2026-07-01", "收入": "-4500", "支出": "0", "余额": "100"}],
        project_id="p1",
        source_file_id="f1",
    )

    assert errors == []
    assert transactions[0].income_amount == 0
    assert transactions[0].expense_amount == 4500
    assert transactions[0].debit_credit_flag == "debit"
    assert transactions[0].normalized_fields["direction_source"] == "signed_income_column"


def test_negative_value_in_expense_column_is_moved_to_income():
    transactions, errors = rows_to_transactions(
        [{"交易日期": "2026-07-01", "收入": "0", "支出": "-88.50", "余额": "100"}],
        project_id="p1",
        source_file_id="f1",
    )

    assert errors == []
    assert transactions[0].income_amount == 88.50
    assert transactions[0].expense_amount == 0
    assert transactions[0].debit_credit_flag == "credit"


def test_transaction_type_resolves_direction_without_flag():
    transactions, errors = rows_to_transactions(
        [{"交易时间": "20250101100000", "交易金额": "88", "交易类型": "商户消费", "交易余额": "12"}],
        project_id="p1",
        source_file_id="f1",
    )

    assert errors == []
    assert transactions[0].expense_amount == 88
    assert transactions[0].normalized_fields["direction_source"] == "transaction_type"


def test_credit_balance_change_resolves_ambiguous_interest_direction():
    transactions, errors = rows_to_transactions(
        [
            {"交易时间": "20250101100000", "本方账号": "6222", "交易金额": "100", "交易类型": "账单分期", "交易余额": "100"},
            {"交易时间": "20250102100000", "本方账号": "6222", "交易金额": "50", "交易类型": "消费分期", "交易余额": "150"},
            {"交易时间": "20250103100000", "本方账号": "6222", "交易金额": "10", "交易类型": "利息", "交易余额": "160"},
        ],
        project_id="p1",
        source_file_id="f1",
    )

    assert errors == []
    assert transactions[2].expense_amount == 10
    assert transactions[2].normalized_fields["direction_source"] == "balance_change"


def test_new_credit_card_headers_and_signed_amounts_are_standardized():
    transactions, errors = rows_to_transactions(
        [
            {
                "姓名": "测试人员002",
                "卡号": "6222000012345678",
                "账户号": "0200012345",
                "证件号": "110000199001010000",
                "交易代码描述": "消费",
                "入账日期": "2026-07-01",
                "入账金额": "88.50",
                "入账币种": "人民币",
                "交易描述": "商户消费",
                "交易对手账号": "6217000011112222",
                "交易对手户名": "某商户",
                "交易对手开户行号": "105000000000",
                "交易对手开户行名": "中国建设银行",
            },
            {
                "姓名": "测试人员002",
                "卡号": "6222000012345678",
                "账户号": "0200012345",
                "证件号": "110000199001010000",
                "交易代码描述": "转账还款",
                "入账日期": "2026-07-02",
                "入账金额": "-50.00",
                "入账币种": "CNY",
                "交易描述": "信用卡还款",
            },
            {
                "姓名": "测试人员002",
                "卡号": "6222000012345678",
                "账户号": "0200012345",
                "交易代码描述": "手续费",
                "入账日期": "2026-07-03",
                "入账金额": "2.00",
                "入账币种": "CNY",
                "交易描述": "年费",
            },
        ],
        project_id="p1",
        source_file_id="f1",
    )

    assert errors == []
    assert transactions[0].account_name == "测试人员002"
    assert transactions[0].account_number == "0200012345"
    assert transactions[0].card_number == "6222000012345678"
    assert transactions[0].expense_amount == 88.50
    assert transactions[0].income_amount == 0
    assert transactions[0].counterparty_bank_code == "105000000000"
    assert transactions[0].currency == "CNY"
    assert transactions[0].normalized_fields["direction_source"] == "amount_sign_convention"
    assert transactions[1].income_amount == 50
    assert transactions[1].expense_amount == 0


def test_compound_counterparty_is_split_into_standard_fields():
    transactions, errors = rows_to_transactions(
        [{
            "交易时间": "20260701120000",
            "账号": "6222000012345678",
            "交易金额": "100",
            "交易名": "转入",
            "对手信息": "6217000011112222,张三,中国建设银行",
        }],
        project_id="p1",
        source_file_id="f1",
    )

    assert errors == []
    assert transactions[0].counterparty_account == "6217000011112222"
    assert transactions[0].counterparty_name == "张三"
    assert transactions[0].counterparty_bank == "中国建设银行"
    assert transactions[0].normalized_fields["counterparty_account"] == "6217000011112222"


def test_compound_counterparty_keeps_name_card_internal_account_and_id_separate():
    transactions, errors = rows_to_transactions(
        [{
            "交易时间": "20260701120000",
            "账号": "2039000000000000000274",
            "交易金额": "100",
            "交易名": "转出",
            "对手信息": "2039000000000000000002,6228930000000000001,测试人员甲,110000199001010001",
        }],
        project_id="p1",
        source_file_id="f1",
    )

    assert errors == []
    transaction = transactions[0]
    assert transaction.counterparty_name == "测试人员甲"
    assert transaction.counterparty_account == "6228930000000000001"
    assert transaction.counterparty_card_number == "6228930000000000001"
    assert transaction.counterparty_id_number == "110000199001010001"
    assert transaction.original_counterparty_account == "2039000000000000000002"


def test_compound_counterparty_ignores_business_descriptor_and_status_values():
    transactions, errors = rows_to_transactions(
        [
            {
                "交易时间": "20260701120000",
                "账号": "2039000000000000000274",
                "交易金额": "100",
                "交易名": "转出",
                "对手信息": "代理及中间业务",
            },
            {
                "交易时间": "20260702120000",
                "账号": "2039000000000000000274",
                "交易金额": "200",
                "交易名": "转出",
                "对手信息": "2039000000000000000003,无卡号,测试人员乙,110000199001010002,已销户",
            },
        ],
        project_id="p1",
        source_file_id="f1",
    )

    assert errors == []
    assert transactions[0].counterparty_name is None
    assert transactions[0].counterparty_account == ""
    assert transactions[0].normalized_fields["compound_counterparty_descriptor"] == "代理及中间业务"
    assert transactions[1].counterparty_name == "测试人员乙"
    assert transactions[1].counterparty_account == "2039000000000000000003"
    assert transactions[1].counterparty_id_number == "110000199001010002"


def test_compound_counterparty_never_treats_a_numeric_token_as_a_name():
    transactions, errors = rows_to_transactions(
        [{
            "交易时间": "20260701120000",
            "账号": "2039000000000000000274",
            "交易金额": "100",
            "交易名": "转入",
            "对手信息": "110000199001010001",
        }],
        project_id="p1",
        source_file_id="f1",
    )

    assert errors == []
    assert transactions[0].counterparty_name is None
    assert transactions[0].counterparty_id_number == "110000199001010001"
