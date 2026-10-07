from app.core.config import settings
from app.db.duckdb import get_duckdb_connection, run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.analysis_refresh_service import analysis_refresh_service
from app.services.fund_source_service import fund_source_service
from app.services.review_service import review_service
from app.services.analysis_service import analysis_service


PROJECT_ID = "review-refresh-project"
TRANSACTION_ID = "review-refresh-transaction"


def _setup(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '复核刷新测试', 'REVIEW-REFRESH')",
            (PROJECT_ID,),
        )
        conn.execute(
            """INSERT INTO source_files
               (id, project_id, original_filename, stored_path, file_type, file_sha256, file_size, import_status)
               VALUES ('source-1', ?, '流水.xlsx', '/tmp/review.xlsx', 'xlsx', 'review-hash', 1, 'parsed')""",
            (PROJECT_ID,),
        )
        conn.execute(
            """INSERT INTO review_tasks
               (id, project_id, source_file_id, transaction_id, issue_type, issue_detail, status)
               VALUES ('review-1', ?, 'source-1', ?, 'LOW_CONFIDENCE', '识别把握不足', 'pending')""",
            (PROJECT_ID, TRANSACTION_ID),
        )
        conn.execute(
            "INSERT INTO project_people (id, project_id, person_name, verification_status) VALUES ('person-1', ?, '测试账户', 'verified')",
            (PROJECT_ID,),
        )
        conn.execute(
            """INSERT INTO project_accounts
               (id, project_id, account_name, account_number, owner_entity_type, owner_entity_id, verification_status)
               VALUES ('account-1', ?, '测试账户', '62220001', 'person', 'person-1', 'verified')""",
            (PROJECT_ID,),
        )
    with get_duckdb_connection() as conn:
        conn.execute(
            """INSERT INTO transactions
               (transaction_id, project_id, source_file_id, account_name, account_number,
                transaction_date, income_amount, expense_amount, verification_status)
               VALUES (?, ?, 'source-1', '测试账户', '62220001', '2024-01-01', 100, 0, 'needs_review')""",
            [TRANSACTION_ID, PROJECT_ID],
        )


def test_confirming_review_marks_analysis_stale(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    review_service.update_task_status(
        project_id=PROJECT_ID, task_id="review-1", status="confirmed", conclusion="原始流水核对无误",
    )

    state = analysis_refresh_service.get_state(PROJECT_ID)
    assert state["data_version"] == 1
    assert state["status"] == "stale"
    with get_duckdb_connection() as conn:
        assert conn.execute(
            "SELECT verification_status FROM transactions WHERE transaction_id = ?", [TRANSACTION_ID]
        ).fetchone()[0] == "reviewed"


def test_correcting_review_only_increments_data_version_once(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    review_service.correct_transaction_for_task(
        project_id=PROJECT_ID,
        task_id="review-1",
        transaction_payload={"income_amount": "120.00", "transaction_summary": "人工核对"},
    )

    state = analysis_refresh_service.get_state(PROJECT_ID)
    assert state["data_version"] == 1
    with get_duckdb_connection() as conn:
        row = conn.execute(
            "SELECT income_amount, verification_status FROM transactions WHERE transaction_id = ?", [TRANSACTION_ID]
        ).fetchone()
    assert str(row[0]) == "120.00"
    assert row[1] == "reviewed"


def test_manual_fund_source_confirmation_marks_analysis_stale(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    result = fund_source_service.update_manual_source(
        PROJECT_ID, TRANSACTION_ID, "工程款", "依据合同和付款审批单核对",
    )

    assert result is not None
    state = analysis_refresh_service.get_state(PROJECT_ID)
    assert state["data_version"] == 1
    assert state["status"] == "stale"


def test_internal_transfer_confirmation_marks_analysis_stale_only_once(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)

    first = analysis_service.confirm_internal_transfers(PROJECT_ID, "person-1", [TRANSACTION_ID])
    second = analysis_service.confirm_internal_transfers(PROJECT_ID, "person-1", [TRANSACTION_ID])

    assert first["updated_count"] == 1
    assert second["updated_count"] == 0
    state = analysis_refresh_service.get_state(PROJECT_ID)
    assert state["data_version"] == 1
    assert state["status"] == "stale"
    assert state["last_reason"] == "确认本人账户内部划转：person-1"
