from datetime import date

from app.services.analysis_service import ANALYSIS_STATUSES, analysis_service


def test_analysis_only_uses_confirmed_statuses():
    assert ANALYSIS_STATUSES == ("auto_pass", "reviewed")
    assert "needs_review" not in ANALYSIS_STATUSES


def test_counterparty_name_can_be_recovered_from_clear_payment_summary():
    assert analysis_service._counterparty_identity(None, "财付通-丁世惠农资经营部") == (
        "丁世惠农资经营部", "merchant", "summary"
    )


def test_payment_channel_is_not_treated_as_real_person():
    name, object_type, source = analysis_service._counterparty_identity("财付通支付科技有限公司", "微信转账")
    assert name == "微信/财付通（支付渠道）"
    assert object_type == "platform"
    assert source == "original"


def test_cash_ledger_subject_is_not_treated_as_counterparty():
    name, object_type, source = analysis_service._counterparty_identity("库存现金", "现金存入")
    assert name == "现金存取（非交易对象）"
    assert object_type == "channel"
    assert source == "original"


def test_internal_descriptors_status_and_id_numbers_are_not_counterparties():
    for value in ("代理及中间业务", "已销户", "无卡号", "110000199001010001"):
        assert analysis_service._counterparty_identity(value, None) == (
            "未识别记录", "unknown", "unknown"
        )


def test_person_totals_only_auto_exclude_exact_owned_account():
    transactions = [
        {"income_amount": 100, "expense_amount": 0, "counterparty_account": "6222-0001", "counterparty_name": "张某"},
        {"income_amount": 50, "expense_amount": 0, "counterparty_account": "", "counterparty_name": "张某"},
        {"income_amount": 20, "expense_amount": 0, "counterparty_account": "9999", "counterparty_name": "李某"},
    ]
    totals = analysis_service._person_totals(transactions, {"62220001"}, {"张某"})
    assert totals["internal_income"] == 100
    assert totals["external_income"] == 70
    assert totals["possible_internal_transfer_count"] == 1


def test_counterparty_identity_merges_known_aliases_and_multiple_accounts():
    registry = {
        "aliases": {"江城建筑有限公司": {"key": "company:c1", "id": "c1", "name": "江城建筑有限公司", "type": "organization"}},
        "accounts": {"62220001": {"key": "company:c1", "id": "c1", "name": "江城建筑有限公司", "type": "organization"}},
    }
    by_alias = analysis_service._counterparty_group_identity("江城建筑有限责任公司", "", registry)
    by_account = analysis_service._counterparty_group_identity("江城建工", "62220001", registry)
    assert by_alias["group_key"] == "entity:company:c1"
    assert by_account["group_key"] == "entity:company:c1"


def test_counterparty_identity_merges_same_normalized_name_across_accounts():
    first = analysis_service._counterparty_group_identity(" 张 三 ", "6211", {"aliases": {}, "accounts": {}})
    second = analysis_service._counterparty_group_identity("张三", "6222", {"aliases": {}, "accounts": {}})
    assert first["group_key"] == second["group_key"] == "name:张三"


def test_counterparty_same_account_uses_most_common_clear_name():
    rows = [
        ("t1", None, None, 10, 0, "张三", "6222", None, "转账"),
        ("t2", None, None, 20, 0, " 张 三 ", "6222", None, "转账"),
        ("t3", None, None, 30, 0, "张三先生", "6222", None, "转账"),
    ]

    assert analysis_service._preferred_counterparty_names(rows)["6222"] == "张三"


def test_counterparty_queries_exclude_zero_amount_rows():
    import inspect
    source = inspect.getsource(analysis_service.counterparty_rankings) + inspect.getsource(analysis_service.counterparty_transactions)
    assert source.count("COALESCE(income_amount, 0) > 0 OR COALESCE(expense_amount, 0) > 0") == 2
    assert "AS income_amount" in source and "AS expense_amount" in source


def test_counterparty_transactions_applies_offset_after_identity_matching(monkeypatch):
    rows = [
        ("t3", "2026-01-03", "10:00:00", "甲", "6001", 30, 0, 30, "乙", "7001", None, "某银行", "转账", "f", 1, 3),
        ("t2", "2026-01-02", "10:00:00", "甲", "6001", 20, 0, 20, "乙", "7001", None, "某银行", "转账", "f", 1, 2),
        ("t1", "2026-01-01", "10:00:00", "甲", "6001", 10, 0, 10, "乙", "7001", None, "某银行", "转账", "f", 1, 1),
    ]
    columns = [
        "transaction_id", "transaction_date", "transaction_time", "account_name", "account_number",
        "income_amount", "expense_amount", "balance", "counterparty_name", "counterparty_account",
        "counterparty_card_number", "counterparty_bank", "transaction_summary", "source_file_id",
        "source_page", "source_row",
    ]

    class FakeResult:
        def fetchall(self):
            return rows

    class FakeConnection:
        description = [(name,) for name in columns]

        def execute(self, *_args, **_kwargs):
            return FakeResult()

    class FakeContext:
        def __enter__(self):
            return FakeConnection()

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.services.analysis_service.get_duckdb_connection", lambda: FakeContext())
    monkeypatch.setattr(analysis_service, "_counterparty_scope_accounts", lambda *_args: ({"6001"}, {"6001"}))
    monkeypatch.setattr(analysis_service, "_counterparty_registry", lambda *_args: {"aliases": {}, "accounts": {}})
    monkeypatch.setattr(analysis_service, "_counterparty_detail_filter", lambda *_args: ("", []))

    result = analysis_service.counterparty_transactions(
        "p", "name:乙", scope_type="account", scope_id="6001", limit=1, offset=1
    )

    assert result["total"] == 3
    assert result["offset"] == 1
    assert [item["transaction_id"] for item in result["items"]] == ["t2"]


def test_cashflow_category_prefers_manual_source_over_summary_guess():
    category, basis = analysis_service._cashflow_category(
        {"source_manual_type": "工资收入", "transaction_summary": "普通转账"}, "income"
    )
    assert category == "工资、奖金与津补贴"
    assert basis == "人工确认"


def test_cashflow_category_separates_income_and_expense_and_keeps_uncertain_transfer():
    item = {"counterparty_name": "李某", "transaction_summary": "普通转账"}
    income_category, _ = analysis_service._cashflow_category(item, "income")
    expense_category, _ = analysis_service._cashflow_category(item, "expense")
    assert income_category == "其他转账收入（性质待核实）"
    assert expense_category == "其他转账支出（用途待核实）"


def test_cashflow_category_marks_owned_account_transfer_separately():
    assert analysis_service._cashflow_category({}, "expense", internal=True)[0] == "本人账户内部划转"


def test_cashflow_category_keeps_same_name_without_account_pending_confirmation():
    category, basis = analysis_service._cashflow_category(
        {"counterparty_name": "张某", "transaction_summary": "普通转账"},
        "income",
        possible_internal=True,
    )
    assert category == "疑似本人账户划转（待确认）"
    assert "缺少" in basis


def test_cashflow_category_recognizes_common_bank_cash_and_tax_descriptions():
    assert analysis_service._cashflow_category({"transaction_summary": "取款"}, "expense")[0] == "现金取款"
    assert analysis_service._cashflow_category({"transaction_summary": "TAX"}, "expense")[0] == "税费、财政与行政缴款"


def test_estimated_residence_hours_uses_the_next_later_expense():
    transactions = [
        (date(2026, 1, 1), "", "", 100, 0),
        (date(2026, 1, 2), "", "", 0, 20),
        (date(2026, 1, 3), "", "", 50, 0),
        (date(2026, 1, 5), "", "", 0, 50),
    ]

    assert analysis_service._estimated_residence_hours(transactions) == 36.0


def test_counterparty_quick_out_score_uses_bounded_date_index():
    rows = [("甲公司", "7001", 1, 100, 0, date(2026, 1, 1), 0)]
    transactions = [
        (date(2026, 1, 1), "甲公司", "7001", 100, 0),
        (date(2026, 1, 3), "乙公司", "7002", 0, 80),
    ]

    result = analysis_service._score_counterparties(
        rows, transactions, date(2026, 1, 5), [], {}, "张某"
    )

    assert result[0]["quick_in_out_count"] == 1
    assert result[0]["score_components"]["快进快出关联"] == 15
