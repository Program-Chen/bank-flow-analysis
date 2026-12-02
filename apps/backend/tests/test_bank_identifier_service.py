from pathlib import Path
from types import SimpleNamespace

from app.core.config import settings
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services import field_mapping_service
from app.services.bank_identifier_service import BankIdentifierService


def make_service(tmp_path, monkeypatch) -> BankIdentifierService:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    return BankIdentifierService()


def test_card_bin_identifies_issuing_bank(tmp_path, monkeypatch) -> None:
    service = make_service(tmp_path, monkeypatch)
    result = service.recognize(card_number="622202-0000000000000")
    assert result["status"] == "recognized"
    assert result["bank_name"] == "中国工商银行"
    assert result["bank_short_code"] == "ICBC"
    assert result["card_type"] == "DC"
    assert result["card_type_name"] == "借记卡"
    assert result["card_bin"] == "622202"
    assert result["card_number_length"] == 19
    assert "BIN" in result["basis"]
    assert service.recognize(card_number="622202" + "0" * 10)["status"] == "unrecognized"
    assert service.recognize(card_number="622202*" + "0" * 13)["status"] == "unrecognized"


def test_same_bin_resolves_by_card_length(tmp_path, monkeypatch) -> None:
    service = make_service(tmp_path, monkeypatch)
    short = service.recognize(card_number="622303" + "0" * 10)
    long = service.recognize(card_number="622303" + "0" * 12)
    assert (short["bank_short_code"], short["card_type"]) == ("NJCB", "CC")
    assert (long["bank_short_code"], long["card_type"]) == ("ICBC", "DC")


def test_explicit_bank_is_preserved_and_only_compatible_card_details_are_added(tmp_path, monkeypatch) -> None:
    service = make_service(tmp_path, monkeypatch)
    card = "622202" + "0" * 13
    consistent = service.recognize(card_number=card, explicit_bank_name="中国工商银行某支行")
    conflict = service.recognize(card_number=card, explicit_bank_name="中国建设银行")
    assert consistent["branch_name"] == "中国工商银行某支行"
    assert consistent["bank_short_code"] == "ICBC"
    assert conflict["bank_name"] == "中国建设银行"
    assert conflict["card_bin"] is None


def test_catalog_upgrade_keeps_disabled_rules_and_manual_rules(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    legacy_migration = Path(__file__).resolve().parents[1] / "migrations" / "026_bank_identifier_library_sqlite.sql"
    with get_sqlite_connection() as conn:
        conn.executescript(legacy_migration.read_text(encoding="utf-8"))
        conn.execute("UPDATE bank_identifier_entries SET status='disabled' WHERE id='seed-bin-622202'")
        conn.execute(
            """INSERT INTO bank_identifier_entries (id, identifier_type, identifier_value, bank_name)
               VALUES ('manual-test', 'card_bin', '62230390', '测试银行')"""
        )

    run_sqlite_migrations()
    run_sqlite_migrations()
    service = BankIdentifierService()
    assert service.recognize(card_number="622202" + "0" * 13)["status"] == "unrecognized"
    card = "62230390" + "0" * 8
    assert service.recognize(card_number=card)["bank_name"] == "测试银行"
    service.save_entry({
        "identifier_type": "card_bin", "identifier_value": "62230390", "bank_name": "测试银行",
        "bank_short_code": "tst", "card_type": "CC", "card_number_length": 16,
    }, "manual-test")
    assert service.recognize(card_number=card)["bank_short_code"] == "TST"
    assert service.list_entries(keyword="TST")["total"] == 1


def test_import_preserves_card_details_and_does_not_use_corporate_account_as_card(tmp_path, monkeypatch) -> None:
    service = make_service(tmp_path, monkeypatch)
    monkeypatch.setattr(field_mapping_service, "bank_identifier_service", service)
    row = {
        "卡号": "622202" + "0" * 13,
        "日期": "2026-01-01",
        "收入": 100,
        "对方账号": "622303" + "0" * 10,
        "对方户名": "测试有限公司",
    }
    transaction = field_mapping_service.row_to_transaction(
        row, project_id="test", source_file_id="test", source_page=1, source_row=1,
        mapping={"card_number": "卡号", "transaction_date": "日期", "income_amount": "收入",
                 "counterparty_account": "对方账号", "counterparty_name": "对方户名"},
    )
    assert transaction.normalized_fields["bank_recognition"]["card_number_length"] == 19
    assert transaction.normalized_fields["counterparty_bank_recognition"]["status"] == "unrecognized"
    assert service.learn_from_transactions({"id": "test"}, [transaction]) == 0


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
