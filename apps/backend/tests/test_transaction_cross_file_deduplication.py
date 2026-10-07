import gzip
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from app.db.duckdb import get_duckdb_connection, run_duckdb_migrations
from app.db.sqlite import run_sqlite_migrations
from app.core.config import settings
from app.models.transaction import StandardTransaction
from app.services.transaction_service import transaction_service
from app.services.transaction_deduplication_migration_service import transaction_deduplication_migration_service


def _transaction(
    project_id: str,
    source_file_id: str,
    transaction_id: str,
    source_row: int,
    *,
    transaction_time: str = "10:23:06",
    amount: str = "230000.00",
    balance: str | None = "451200.00",
) -> StandardTransaction:
    return StandardTransaction(
        transaction_id=transaction_id,
        project_id=project_id,
        source_file_id=source_file_id,
        source_page=1,
        source_row=source_row,
        account_name="演示村民委员会",
        account_number="622200001111",
        bank_name="测试银行",
        transaction_date="2026-07-01",
        transaction_time=transaction_time,
        income_amount=Decimal(amount),
        expense_amount=Decimal("0"),
        transaction_amount=Decimal(amount),
        debit_credit_flag="credit",
        balance=Decimal(balance) if balance is not None else None,
        counterparty_name="财政局",
        counterparty_account="520000000001",
        transaction_summary="专项资金拨付",
        extraction_confidence=0.99,
        verification_status="auto_pass",
    )


def _cleanup(project_id: str) -> None:
    with get_duckdb_connection() as conn:
        conn.execute("DELETE FROM transaction_duplicate_evidence WHERE project_id = ?", [project_id])
        conn.execute("DELETE FROM transaction_validation_results WHERE project_id = ?", [project_id])
        conn.execute("DELETE FROM risk_clues WHERE project_id = ?", [project_id])
        conn.execute("DELETE FROM transactions WHERE project_id = ?", [project_id])


def test_cross_file_duplicates_count_once_and_keep_each_source_evidence():
    run_duckdb_migrations()
    project_id = f"dedupe-{uuid4()}"
    file_a, file_b = f"a-{uuid4()}", f"b-{uuid4()}"
    a1, a2, b1, b2, b3 = (str(uuid4()) for _ in range(5))
    try:
        transaction_service.replace_file_transactions(file_a, [
            _transaction(project_id, file_a, a1, 10),
            _transaction(project_id, file_a, a2, 11),
        ])
        transaction_service.replace_file_transactions(file_b, [
            _transaction(project_id, file_b, b1, 20),
            _transaction(project_id, file_b, b2, 21),
            _transaction(project_id, file_b, b3, 22, transaction_time="11:00:00", amount="500.00", balance="451700.00"),
        ])

        result = transaction_service.reconcile_project_duplicates(project_id)
        assert result["duplicate_count"] == 2
        assert result["canonical_transaction_count"] == 3
        assert transaction_service.get_file_transaction_count(file_a) == 2
        assert transaction_service.get_file_transaction_count(file_b) == 3
        assert transaction_service.get_file_duplicate_count(project_id, file_b) == 2

        evidence = transaction_service.get_transaction_evidence(project_id, a1)
        assert evidence is not None
        assert evidence["analysis_record_count"] == 1
        assert evidence["source_evidence_count"] == 2
        assert {item["source_file_id"] for item in evidence["locations"]} == {file_a, file_b}

        deletion = transaction_service.delete_file_transactions(project_id, file_a)
        assert deletion["transaction_count"] == 2
        assert deletion["promoted_transaction_count"] == 2
        with get_duckdb_connection() as conn:
            remaining = conn.execute(
                "SELECT transaction_id, source_file_id FROM transactions WHERE project_id = ? ORDER BY transaction_id",
                [project_id],
            ).fetchall()
        assert len(remaining) == 3
        assert {row[1] for row in remaining} == {file_b}
        assert {a1, a2}.issubset({row[0] for row in remaining})
    finally:
        _cleanup(project_id)


def test_weak_same_amount_rows_are_not_merged_without_time_balance_or_reference():
    run_duckdb_migrations()
    project_id = f"dedupe-weak-{uuid4()}"
    file_a, file_b = f"a-{uuid4()}", f"b-{uuid4()}"
    try:
        first = _transaction(project_id, file_a, str(uuid4()), 10, transaction_time="", balance=None)
        second = _transaction(project_id, file_b, str(uuid4()), 20, transaction_time="", balance=None)
        first.counterparty_account = None
        second.counterparty_account = None
        transaction_service.replace_file_transactions(file_a, [first])
        transaction_service.replace_file_transactions(file_b, [second])

        result = transaction_service.reconcile_project_duplicates(project_id)
        assert result["duplicate_count"] == 0
        assert result["canonical_transaction_count"] == 2
    finally:
        _cleanup(project_id)


def test_cross_channel_internal_account_and_card_number_are_deduplicated():
    run_duckdb_migrations()
    project_id = f"dedupe-alias-{uuid4()}"
    file_a, file_b = f"a-{uuid4()}", f"b-{uuid4()}"
    try:
        internal = _transaction(project_id, file_a, str(uuid4()), 10)
        internal.account_number = "101000000000010"
        internal.card_number = "6228410000000000624"
        card = _transaction(project_id, file_b, str(uuid4()), 20)
        card.account_number = "6228 4100-0000 0000 624"
        card.card_number = None
        transaction_service.replace_file_transactions(file_a, [internal])
        transaction_service.replace_file_transactions(file_b, [card])

        result = transaction_service.reconcile_project_duplicates(project_id)

        assert result["duplicate_count"] == 1
        assert result["canonical_transaction_count"] == 1
    finally:
        _cleanup(project_id)


def test_historical_deduplication_migration_is_backed_up_and_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    project_id = f"dedupe-migration-{uuid4()}"
    file_a, file_b = f"a-{uuid4()}", f"b-{uuid4()}"
    transaction_service.replace_file_transactions(file_a, [
        _transaction(project_id, file_a, str(uuid4()), 10),
    ])
    transaction_service.replace_file_transactions(file_b, [
        _transaction(project_id, file_b, str(uuid4()), 20),
    ])

    first = transaction_deduplication_migration_service.run_once()
    second = transaction_deduplication_migration_service.run_once()

    assert first["status"] == "applied"
    assert first["duplicate_count"] == 1
    assert first["affected_project_ids"] == [project_id]
    assert len(first["backup_files"]) == 2
    assert all(tmp_path in Path(path).parents for path in first["backup_files"])
    duckdb_backup = next(Path(path) for path in first["backup_files"] if path.endswith(".duckdb.gz"))
    with gzip.open(duckdb_backup, "rb") as backup_file:
        assert backup_file.read(4) != b""
    assert second["status"] == "already_applied"
    assert second["duplicate_count"] == 1
