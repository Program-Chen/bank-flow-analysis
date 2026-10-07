import json

from app.core.config import settings
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.log_service import sanitize_historical_operation_logs_once, write_operation_log


def test_operation_log_masks_sensitive_numbers_in_nested_details_and_text(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    account = "6222000012345678901"
    phone = "13800138000"
    identity = "110000199001010003"
    write_operation_log(
        project_id=None,
        user_id=None,
        action_type="SECURITY_TEST",
        target_type="bank_account",
        target_id=account,
        detail={
            "account_number": account,
            "nested": {"phone": phone, "id_card_no": identity},
            "source_text": f"账户{account}，手机{phone}，身份证{identity}",
            "safe_reference": "file-1",
        },
    )

    with get_sqlite_connection() as conn:
        row = conn.execute(
            "SELECT target_id, detail_json FROM operation_logs WHERE action_type = 'SECURITY_TEST'"
        ).fetchone()
    detail = json.loads(row["detail_json"])

    assert account not in row["target_id"]
    assert row["target_id"].startswith("masked:")
    assert row["target_id"].endswith(":8901")
    assert account not in row["detail_json"]
    assert phone not in row["detail_json"]
    assert identity not in row["detail_json"]
    assert detail["account_number"].endswith("8901")
    assert detail["nested"]["phone"].endswith("8000")
    assert detail["nested"]["id_card_no"].endswith("0003")
    assert detail["safe_reference"] == "file-1"


def test_historical_operation_log_sanitization_is_idempotent(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    account = "6222000099998888777"
    phone = "13900139000"
    with get_sqlite_connection() as conn:
        conn.execute(
            """INSERT INTO operation_logs
               (id, project_id, user_id, action_type, target_type, target_id, detail_json)
               VALUES ('legacy-log', NULL, NULL, 'LEGACY', 'bank_account', ?, ?)""",
            (account, json.dumps({"account_number": account, "note": f"联系电话{phone}"}, ensure_ascii=False)),
        )

    first = sanitize_historical_operation_logs_once()
    second = sanitize_historical_operation_logs_once()

    assert first == {"status": "applied", "scanned_count": 1, "updated_count": 1}
    assert second["status"] == "already_applied"
    assert second["scanned_count"] == 1
    assert second["updated_count"] == 1
    with get_sqlite_connection() as conn:
        row = conn.execute(
            "SELECT target_id, detail_json FROM operation_logs WHERE id = 'legacy-log'"
        ).fetchone()
    assert account not in row["target_id"]
    assert account not in row["detail_json"]
    assert phone not in row["detail_json"]
