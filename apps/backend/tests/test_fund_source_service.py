from decimal import Decimal

from app.services.fund_source_service import FundSourceService


def make_row(**overrides):
    values = {
        "transaction_id": "t1", "account_number": "A1", "account_name": "张三", "bank_name": "甲银行",
        "income": Decimal("100.00"), "expense": Decimal("0.00"), "counterparty": "李四",
        "counterparty_account": "B1", "counterparty_bank": "乙银行", "summary": "转账",
        "channel": "网银", "raw_json": "{}",
    }
    values.update(overrides)
    return tuple(values[key] for key in ("transaction_id", "account_number", "account_name", "bank_name", "income", "expense", "counterparty", "counterparty_account", "counterparty_bank", "summary", "channel", "raw_json"))


def test_classifies_same_owner_account_transfer():
    ownership = {"A1": {"owner_entity_id": "p1", "bank_name": "甲银行"}, "B1": {"owner_entity_id": "p1", "bank_name": "乙银行"}}
    result = FundSourceService()._classify_transaction(make_row(), ownership)
    assert result["rule_code"] == "SOURCE_OWN_ACCOUNT"
    assert result["trace_status"] == "未穿透"


def test_classifies_cash_deposit_and_same_name_unknown_account():
    service = FundSourceService()
    cash = service._classify_transaction(make_row(counterparty="", counterparty_account="", summary="存款"), {})
    same_name = service._classify_transaction(make_row(counterparty="张三", counterparty_account="C1"), {})
    assert cash["rule_code"] == "SOURCE_CASH"
    assert same_name["rule_code"] == "SOURCE_SAME_NAME_ACCOUNT"
