from types import SimpleNamespace

from app.core.config import settings
from app.db.sqlite import run_sqlite_migrations
from app.services.bank_identifier_service import BankIdentifierService


def make_service(tmp_path, monkeypatch) -> BankIdentifierService:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    return BankIdentifierService()


def test_card_bin_identifies_issuing_bank(tmp_path, monkeypatch) -> None:
    service = make_service(tmp_path, monkeypatch)
    result = service.recognize(card_number="6222021234567890")
    assert result["status"] == "recognized"
    assert result["bank_name"] == "中国工商银行"
    assert "BIN" in result["basis"]


def test_ordinary_account_prefix_is_not_mistaken_for_bank_code(tmp_path, monkeypatch) -> None:
    service = make_service(tmp_path, monkeypatch)
    account_result = service.recognize(account_number="2039000000000000000001")
    code_result = service.recognize(bank_code="203123456789")
    assert account_result["status"] == "unrecognized"
    assert code_result["bank_name"] == "中国农业发展银行"


def test_conflicting_exact_account_stops_automatic_fill(tmp_path, monkeypatch) -> None:
    service = make_service(tmp_path, monkeypatch)
    base = {
        "identifier_type": "account_exact",
        "identifier_value": "101000000000049",
        "branch_name": "",
        "confidence": 0.98,
        "status": "active",
    }
    service.save_entry({**base, "bank_name": "贵阳银行"})
    service.save_entry({**base, "bank_name": "贵州银行"})
    result = service.recognize(account_number=base["identifier_value"])
    assert result["status"] == "ambiguous"
    assert result["display_name"] is None
    assert {item["bank_name"] for item in result["candidates"]} == {"贵阳银行", "贵州银行"}


def test_imported_explicit_bank_is_learned_for_next_file(tmp_path, monkeypatch) -> None:
    service = make_service(tmp_path, monkeypatch)
    transaction = SimpleNamespace(
        account_number="101000000000049",
        card_number=None,
        bank_name="贵阳银行",
        original_fields={"开户行": "贵阳银行南明支行"},
        normalized_fields={"header_mapping": {"bank_name": "开户行"}},
        original_counterparty_bank=None,
        counterparty_account=None,
    )
    learned = service.learn_from_transactions(
        {"id": "file-1", "project_id": "project-1", "detected_bank_name": None},
        [transaction],
    )
    result = service.recognize(account_number="101000000000049")
    assert learned == 1
    assert result["status"] == "recognized"
    assert result["bank_name"] == "贵阳银行"
    assert result["branch_name"] == "贵阳银行南明支行"


def test_payment_channel_and_placeholder_account_are_not_learned(tmp_path, monkeypatch) -> None:
    service = make_service(tmp_path, monkeypatch)
    assert service._learn_exact(number="00000000", bank_value="中国建设银行", project_id=None, source_file_id=None) == 0
    assert service._learn_exact(number="0011000000000000001", bank_value="中国银联股份有限公司", project_id=None, source_file_id=None) == 0
    assert service._learn_exact(number="0133000000000001", bank_value="支付宝（借记）", project_id=None, source_file_id=None) == 0
