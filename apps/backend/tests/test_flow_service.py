from app.services.flow_service import FlowService
from app.core.config import settings
from app.db.duckdb import get_duckdb_connection, run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.flow_request_service import flow_request_service
from app.services.import_service import import_service
from uuid import uuid4


def test_flow_service_has_public_trace_methods():
    service = FlowService()

    assert callable(service.list_income_transactions)
    assert callable(service.trace_outflow)


def test_account_trace_list_combines_internal_account_and_card_alias(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_duckdb_migrations()
    linked_card = "6222000000007777"
    _insert_transaction(
        "account-list-alias", "2039 0800-017777", "2024-11-01", 0, 5000, "X",
        card_number=linked_card,
    )

    rows = FlowService().list_account_transactions(
        "p1", "6222 0000-0000 7777", direction="source", min_amount=0,
    )

    assert [item["transaction_id"] for item in rows] == ["account-list-alias"]
    assert rows[0]["account_number"] == "2039 0800-017777"
    assert rows[0]["card_number"] == linked_card


def _insert_transaction(transaction_id: str, account: str, date: str, income: float, expense: float, counterparty: str, card_number: str = "", source_file_id: str = "f1", time: str | None = None, source_row: int | None = None, counterparty_card_number: str = "") -> None:
    with get_duckdb_connection() as conn:
        conn.execute(
            """INSERT INTO transactions
               (transaction_id, project_id, source_file_id, account_name, account_number, transaction_date,
                transaction_time, source_row, income_amount, expense_amount, counterparty_name,
                counterparty_account, counterparty_card_number, card_number, verification_status)
               VALUES (?, 'p1', ?, '测试账户', ?, ?, ?, ?, ?, ?, '对方', ?, ?, ?, 'auto_pass')""",
            [
                transaction_id, source_file_id, account, date, time, source_row,
                income, expense, counterparty, counterparty_card_number, card_number,
            ],
        )


def test_multi_level_trace_uses_counterparty_card_when_internal_number_is_not_imported(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")

    linked_card = "6222000000008888"
    linked_account = "20390800010001"
    stored_linked_account = "2039 0800-010001"
    _insert_transaction(
        "expense-card-start", "A", "2024-08-01", 0, 5000, "BANK-INTERNAL-B",
        counterparty_card_number=linked_card,
    )
    _insert_transaction(
        "b-card-downstream", stored_linked_account, "2024-08-02", 0, 5000, "C",
        card_number=linked_card,
    )
    _insert_transaction(
        "income-card-start", "A", "2024-09-02", 5000, 0, "BANK-INTERNAL-B",
        counterparty_card_number=linked_card,
    )
    _insert_transaction(
        "b-card-upstream", stored_linked_account, "2024-09-01", 5000, 0, "D",
        card_number=linked_card,
    )

    service = FlowService()
    destination = service.trace_multi_level(
        "p1", "expense-card-start", window_days=3, max_depth=3, direction="destination"
    )
    source = service.trace_multi_level(
        "p1", "income-card-start", window_days=3, max_depth=3, direction="source"
    )

    assert destination["source_transaction"]["counterparty_card_number"] == linked_card
    internal_match = flow_request_service.find_imported_account("p1", "BANK-INTERNAL-B")
    card_match = flow_request_service.find_imported_account("p1", linked_card)
    assert internal_match is None, internal_match
    assert card_match is not None, card_match
    assert service._account_import_match("p1", "BANK-INTERNAL-B", linked_card) is not None
    assert service._resolve_imported_account("p1", "BANK-INTERNAL-B", linked_card) == linked_account
    assert service._find_outflows("p1", linked_account, "2024-08-01", None, None, 3, ["expense-card-start"])
    assert any(
        path["level"] == 2 and path["outflow"]["transaction_id"] == "b-card-downstream"
        for path in destination["paths"]
    ), destination
    assert any(
        path["level"] == 2 and path["inflow"]["transaction_id"] == "b-card-upstream"
        for path in source["paths"]
    )


def test_multi_level_trace_supports_source_and_destination_from_either_direction(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_duckdb_migrations()
    _insert_transaction("income-start", "A", "2024-01-02", 10000, 0, "B")
    _insert_transaction("b-upstream", "B", "2024-01-01", 10000, 0, "C")
    _insert_transaction("expense-start", "A", "2024-02-02", 0, 8000, "B")
    _insert_transaction("b-downstream", "B", "2024-02-03", 0, 8000, "D")

    service = FlowService()
    source = service.trace_multi_level("p1", "income-start", window_days=3, max_depth=3, direction="source")
    destination = service.trace_multi_level("p1", "expense-start", window_days=3, max_depth=3, direction="destination")

    assert source["direction"] == "source"
    assert any(path["level"] == 2 and path["inflow"]["counterparty_account"] == "C" for path in source["paths"])
    assert destination["direction"] == "destination"
    assert any(path["level"] == 2 and path["outflow"]["counterparty_account"] == "D" for path in destination["paths"])


def test_flow_request_list_deduplicates_and_marks_imported_account(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")

    first = flow_request_service.add_item("p1", {"account_number": " 6222 001 ", "account_name": "张某", "trace_direction": "source"})
    second = flow_request_service.add_item("p1", {"account_number": "6222001", "bank_name": "测试银行", "trace_direction": "destination"})
    assert first["id"] == second["id"]
    assert len(flow_request_service.list_items("p1")) == 1

    _insert_transaction("imported", "6222001", "2024-03-01", 1, 0, "X")
    assert flow_request_service.list_items("p1")[0]["status"] == "imported"


def test_flow_request_recognizes_imported_card_number_alias(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")

    _insert_transaction("imported-card", "20390800010001", "2024-03-01", 1, 0, "X", "6222001234567890")

    try:
        flow_request_service.add_item("p1", {"account_number": "6222 0012-3456 7890"})
    except ValueError as exc:
        assert str(exc) == "该账户已经在当前项目中，关联项目账号为 20390800010001，无需加入待调取清单"
    else:
        raise AssertionError("关联卡号已导入时不应加入待调取清单")


def test_flow_request_sync_records_import_file_and_alias_match(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")
        conn.execute(
            """INSERT INTO source_files
               (id, project_id, original_filename, stored_path, file_type, file_sha256, file_size, import_status)
               VALUES ('new-file', 'p1', '调取回来的流水.xlsx', '/tmp/test.xlsx', 'xlsx', 'hash', 1, 'parsed')"""
        )
        conn.execute(
            """INSERT INTO account_number_aliases
               (id, project_id, canonical_number, alias_number)
               VALUES (?, 'p1', '6222001234567890', '20390800010001')""",
            (str(uuid4()),),
        )
    item = flow_request_service.add_item("p1", {"account_number": "20390800010001", "account_name": "待调取账户"})
    _insert_transaction("new-import-1", "6222001234567890", "2024-05-01", 100, 0, "X", "6222001234567890", "new-file")
    _insert_transaction("new-import-2", "6222001234567890", "2024-05-02", 0, 50, "Y", "6222001234567890", "new-file")

    result = flow_request_service.sync_imported_accounts("p1", "new-file")
    synced = next(row for row in flow_request_service.list_items("p1") if row["id"] == item["id"])

    assert result["updated_count"] == 1
    assert synced["status"] == "imported"
    assert synced["imported_account_number"] == "6222001234567890"
    assert synced["imported_source_filename"] == "调取回来的流水.xlsx"
    assert synced["imported_transaction_count"] == 2
    assert synced["imported_at"]


def test_flow_request_import_provenance_does_not_change_when_list_is_refreshed(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")
        conn.execute(
            """INSERT INTO source_files
               (id, project_id, original_filename, stored_path, file_type, file_sha256, file_size, import_status)
               VALUES ('requested-file', 'p1', '本次调取流水.xlsx', '/tmp/requested.xlsx', 'xlsx', 'requested-hash', 1, 'parsed')"""
        )
        conn.execute(
            """INSERT INTO source_files
               (id, project_id, original_filename, stored_path, file_type, file_sha256, file_size, import_status)
               VALUES ('historical-file', 'p1', '历史流水.xlsx', '/tmp/historical.xlsx', 'xlsx', 'historical-hash', 1, 'parsed')"""
        )
    item = flow_request_service.add_item("p1", {"account_number": "6222001234567890"})
    _insert_transaction("requested-1", "6222001234567890", "2024-06-01", 100, 0, "X", source_file_id="requested-file")
    for index in range(3):
        _insert_transaction(
            f"historical-{index}", "6222001234567890", f"2024-05-0{index + 1}", 10, 0, "Y",
            source_file_id="historical-file",
        )

    result = flow_request_service.sync_imported_accounts("p1", "requested-file")
    refreshed = next(row for row in flow_request_service.list_items("p1") if row["id"] == item["id"])

    assert result["updated_count"] == 1
    assert refreshed["status"] == "imported"
    assert refreshed["imported_source_file_id"] == "requested-file"
    assert refreshed["imported_source_filename"] == "本次调取流水.xlsx"
    assert refreshed["imported_transaction_count"] == 1


def test_flow_request_reopens_when_its_imported_file_is_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")
        conn.execute(
            """INSERT INTO source_files
               (id, project_id, original_filename, stored_path, file_type, file_sha256, file_size, import_status)
               VALUES ('removed-file', 'p1', '已调取流水.xlsx', '/tmp/removed.xlsx', 'xlsx', 'removed-hash', 1, 'parsed')"""
        )
    item = flow_request_service.add_item("p1", {"account_number": "6222001234567890"})
    _insert_transaction("removed-transaction", "6222001234567890", "2024-07-01", 100, 0, "X", source_file_id="removed-file")
    flow_request_service.sync_imported_accounts("p1", "removed-file")
    with get_duckdb_connection() as conn:
        conn.execute("DELETE FROM transactions WHERE source_file_id = 'removed-file'")

    result = flow_request_service.reconcile_deleted_import("p1", "removed-file")
    reopened = next(row for row in flow_request_service.list_items("p1") if row["id"] == item["id"])

    assert result["reopened_count"] == 1
    assert result["rematched_count"] == 0
    assert reopened["status"] == "obtained"
    assert reopened["imported_source_file_id"] is None
    assert reopened["imported_transaction_count"] is None


def test_flow_request_rematches_to_remaining_file_after_import_deletion(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")
        for file_id, filename in (("removed-file", "本次调取.xlsx"), ("remaining-file", "仍在项目中的流水.xlsx")):
            conn.execute(
                """INSERT INTO source_files
                   (id, project_id, original_filename, stored_path, file_type, file_sha256, file_size, import_status)
                   VALUES (?, 'p1', ?, ?, 'xlsx', ?, 1, 'parsed')""",
                (file_id, filename, f"/tmp/{file_id}.xlsx", f"hash-{file_id}"),
            )
    item = flow_request_service.add_item("p1", {"account_number": "6222001234567890"})
    _insert_transaction("removed-transaction", "6222001234567890", "2024-07-01", 100, 0, "X", source_file_id="removed-file")
    _insert_transaction("remaining-transaction", "6222001234567890", "2024-07-02", 100, 0, "Y", source_file_id="remaining-file")
    flow_request_service.sync_imported_accounts("p1", "removed-file")
    with get_duckdb_connection() as conn:
        conn.execute("DELETE FROM transactions WHERE source_file_id = 'removed-file'")

    result = flow_request_service.reconcile_deleted_import("p1", "removed-file")
    rematched = next(row for row in flow_request_service.list_items("p1") if row["id"] == item["id"])

    assert result["rematched_count"] == 1
    assert result["reopened_count"] == 0
    assert rematched["status"] == "imported"
    assert rematched["imported_source_file_id"] == "remaining-file"
    assert rematched["imported_source_filename"] == "仍在项目中的流水.xlsx"


def test_import_file_deletion_reconciles_completed_flow_request(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")
        conn.execute(
            """INSERT INTO source_files
               (id, project_id, original_filename, stored_path, file_type, file_sha256, file_size, import_status)
               VALUES ('removed-file', 'p1', '已调取流水.xlsx', '/tmp/removed.xlsx', 'xlsx', 'removed-hash', 1, 'parsed')"""
        )
    item = flow_request_service.add_item("p1", {"account_number": "6222001234567890"})
    _insert_transaction("removed-transaction", "6222001234567890", "2024-08-01", 100, 0, "X", source_file_id="removed-file")
    flow_request_service.sync_imported_accounts("p1", "removed-file")

    cleanup = import_service.delete_registered_file(project_id="p1", source_file_id="removed-file")
    reopened = next(row for row in flow_request_service.list_items("p1") if row["id"] == item["id"])

    assert cleanup is not None
    assert cleanup["transaction_count"] == 1
    assert cleanup["flow_request_reconcile"]["reopened_count"] == 1
    assert reopened["status"] == "obtained"
    with get_duckdb_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM transactions WHERE source_file_id = 'removed-file'").fetchone()[0] == 0


def test_flow_request_recognizes_stored_account_alias_and_reports_project_account(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")
        conn.execute(
            """INSERT INTO account_number_aliases
               (id, project_id, canonical_number, alias_number)
               VALUES (?, 'p1', '6222001234567890', '20390800010001')""",
            (str(uuid4()),),
        )
    _insert_transaction("imported-alias", "6222001234567890", "2024-03-01", 1, 0, "X", "6222001234567890")

    match = flow_request_service.find_imported_account("p1", "20390800010001")
    assert match is not None
    assert match["matched_account_number"] == "6222001234567890"
    assert match["matched_by_alias"] is True

    try:
        flow_request_service.add_item("p1", {"account_number": "20390800010001"})
    except ValueError as exc:
        assert str(exc) == "该账户已经在当前项目中，关联项目账号为 6222001234567890，无需加入待调取清单"
    else:
        raise AssertionError("项目中的关联账号不应加入待调取清单")


def test_flow_trace_uses_canonical_account_for_stored_alias(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")
        conn.execute(
            """INSERT INTO account_number_aliases
               (id, project_id, canonical_number, alias_number)
               VALUES (?, 'p1', 'B', 'B-INTERNAL')""",
            (str(uuid4()),),
        )
    _insert_transaction("expense-start-alias", "A", "2024-04-01", 0, 5000, "B-INTERNAL")
    _insert_transaction("b-downstream-alias", "B", "2024-04-02", 0, 5000, "C")

    result = FlowService().trace_multi_level("p1", "expense-start-alias", window_days=3, max_depth=3, direction="destination")

    assert result is not None
    assert any(path["level"] == 2 and path["outflow"]["counterparty_account"] == "C" for path in result["paths"])


def test_multi_level_totals_keep_start_transaction_amount(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_duckdb_migrations()
    _insert_transaction("income-start", "A", "2024-06-01", 10000, 0, "X", time="09:00:00", source_row=1)
    _insert_transaction("a-out-1", "A", "2024-06-01", 0, 6000, "B", time="10:00:00", source_row=2)
    _insert_transaction("a-out-2", "A", "2024-06-01", 0, 4000, "C", time="11:00:00", source_row=3)

    destination = FlowService().trace_multi_level("p1", "income-start", window_days=1, max_depth=1)

    assert destination["source_amount"] == "10000.00"
    assert destination["first_level_amount"] == "10000.00"
    assert destination["first_level_ratio"] == 1.0


def test_flow_trace_respects_same_day_transaction_order(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_duckdb_migrations()
    _insert_transaction("before-out", "A", "2024-07-01", 0, 5000, "B", time="08:00:00", source_row=1)
    _insert_transaction("income-start", "A", "2024-07-01", 5000, 0, "X", time="09:00:00", source_row=2)
    _insert_transaction("after-out", "A", "2024-07-01", 0, 5000, "C", time="10:00:00", source_row=3)

    result = FlowService().trace_outflow("p1", "income-start", window_days=1)

    assert [item["transaction_id"] for item in result["outflows"]] == ["after-out"]


def test_single_level_trace_marks_imported_counterparty_by_card_alias(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")

    linked_card = "6222000000009999"
    _insert_transaction("linked-account", "20390800019999", "2024-10-01", 1, 0, "X", card_number=linked_card)
    _insert_transaction("income-for-outflow", "A", "2024-10-02", 6000, 0, "X", time="09:00:00", source_row=1)
    _insert_transaction(
        "outflow-by-card", "A", "2024-10-02", 0, 6000, "BANK-INTERNAL-X",
        time="10:00:00", source_row=2, counterparty_card_number=linked_card,
    )
    _insert_transaction(
        "inflow-by-card", "A", "2024-10-03", 6000, 0, "BANK-INTERNAL-X",
        time="09:00:00", source_row=3, counterparty_card_number=linked_card,
    )
    _insert_transaction("expense-after-inflow", "A", "2024-10-03", 0, 6000, "Y", time="10:00:00", source_row=4)

    service = FlowService()
    destination = service.trace_outflow("p1", "income-for-outflow", window_days=1)
    source = service.trace_inflow("p1", "expense-after-inflow", window_days=1)

    outflow = next(item for item in destination["outflows"] if item["transaction_id"] == "outflow-by-card")
    inflow = next(item for item in source["inflows"] if item["transaction_id"] == "inflow-by-card")
    assert outflow["counterparty_imported"] is True
    assert outflow["counterparty_imported_match"]["matched_account_number"] == "20390800019999"
    assert inflow["counterparty_imported"] is True
    assert inflow["counterparty_imported_match"]["matched_account_number"] == "20390800019999"


def test_trace_marks_account_and_card_conflict_without_requesting_more_flow(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")

    conflicting_card = "6222000000006666"
    _insert_transaction("imported-by-account", "20390800016666", "2024-12-01", 1, 0, "X")
    _insert_transaction("imported-by-card", "20390800026666", "2024-12-01", 1, 0, "X", card_number=conflicting_card)
    _insert_transaction("conflict-income", "A", "2024-12-02", 10000, 0, "X", time="09:00:00", source_row=1)
    _insert_transaction(
        "conflict-outflow", "A", "2024-12-02", 0, 10000, "20390800016666",
        time="10:00:00", source_row=2, counterparty_card_number=conflicting_card,
    )

    service = FlowService()
    single = service.trace_outflow("p1", "conflict-income", window_days=1)
    multi = service.trace_multi_level("p1", "conflict-income", window_days=1, max_depth=3)

    conflict_item = next(item for item in single["outflows"] if item["transaction_id"] == "conflict-outflow")
    conflict_path = next(path for path in multi["paths"] if path["outflow"]["transaction_id"] == "conflict-outflow")
    assert conflict_item["counterparty_imported"] is False
    assert conflict_item["account_field_conflict"] is True
    assert conflict_path["next_account_tracked"] is False
    assert conflict_path["account_field_conflict"] is True
    assert "分别指向不同的已导入账户" in conflict_path["stop_reason"]
    assert multi["untracked_accounts"][0]["requestable"] is False
