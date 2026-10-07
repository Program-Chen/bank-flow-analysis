import json
import sqlite3
from contextlib import contextmanager
from decimal import Decimal
from uuid import uuid4

import pytest

from app.core.config import settings
from app.db.duckdb import get_duckdb_connection, run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.models.transaction import StandardTransaction
from app.services.extended_field_service import ExtendedFieldService
from app.services.graph_service import GraphService
from app.services.search_service import SearchService
from app.services.statistics_service import statistics_service
from app.services.task_service import TaskService
from app.services.transaction_service import TransactionService


@pytest.fixture
def databases(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()


def transaction(source_file="file-1", **changes):
    values = dict(
        transaction_id=str(uuid4()), project_id="project-1", source_file_id=source_file,
        source_page=1, source_row=1, account_name="测试人员", account_number="622200001111",
        transaction_date="2026-07-01", transaction_time="10:00:00",
        income_amount=Decimal("20.01"), expense_amount=Decimal(0), balance=Decimal("100.01"),
        counterparty_name="测试公司", counterparty_account="520000001111", verification_status="auto_pass",
    )
    values.update(changes)
    return StandardTransaction(**values)


def test_sqlite_context_commits_and_closes(databases):
    with get_sqlite_connection() as conn:
        conn.execute("CREATE TABLE connection_test (id INTEGER)")
        conn.execute("INSERT INTO connection_test VALUES (1)")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        conn.execute("SELECT 1")
    with get_sqlite_connection() as fresh:
        assert fresh.execute("SELECT id FROM connection_test").fetchone()[0] == 1


def test_sqlite_context_rolls_back_and_closes(databases):
    with get_sqlite_connection() as conn:
        conn.execute("CREATE TABLE connection_test (id INTEGER)")
    with pytest.raises(ValueError):
        with get_sqlite_connection() as conn:
            conn.execute("INSERT INTO connection_test VALUES (1)")
            raise ValueError("test failure")
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        conn.execute("SELECT 1")
    with get_sqlite_connection() as fresh:
        assert fresh.execute("SELECT COUNT(*) FROM connection_test").fetchone()[0] == 0


def test_failed_reparse_preserves_previous_transactions(databases, monkeypatch):
    service = TransactionService()
    original = transaction()
    service.replace_file_transactions("file-1", [original])

    def fail_insert(*args, **kwargs):
        raise RuntimeError("insert failed")

    monkeypatch.setattr("app.services.transaction_service.bulk_insert", fail_insert)
    with pytest.raises(RuntimeError, match="insert failed"):
        service.replace_file_transactions("file-1", [transaction(income_amount=Decimal("999"))])
    with get_duckdb_connection() as conn:
        row = conn.execute("SELECT transaction_id, income_amount FROM transactions").fetchone()
    assert row == (original.transaction_id, Decimal("20.01"))


def test_duplicate_references_are_rewritten_once_per_project(databases, monkeypatch):
    service = TransactionService()
    originals = [transaction(source_row=index) for index in range(1, 4)]
    duplicates = [transaction("file-2", source_row=index) for index in range(1, 4)]
    service.replace_file_transactions("file-1", originals)
    service.replace_file_transactions("file-2", duplicates)
    with get_duckdb_connection() as conn:
        conn.execute(
            "INSERT INTO risk_clues (id, project_id, rule_code, rule_name, risk_level, confidence, involved_transactions_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            ["risk-1", "project-1", "test", "test", "low", 0.5, json.dumps([tx.transaction_id for tx in duplicates])],
        )
    calls = []
    rewrite = service._rewrite_transaction_references

    def track(conn, project_id, replacements):
        calls.append(replacements)
        return rewrite(conn, project_id, replacements)

    monkeypatch.setattr(service, "_rewrite_transaction_references", track)
    assert service.reconcile_project_duplicates("project-1")["duplicate_count"] == 3
    assert len(calls) == 1
    assert len(calls[0]) == 3
    with get_duckdb_connection() as conn:
        rewritten = json.loads(conn.execute("SELECT involved_transactions_json FROM risk_clues WHERE id='risk-1'").fetchone()[0])
    assert rewritten == [tx.transaction_id for tx in originals]


def test_enrichment_handles_new_rows_after_previous_call(databases):
    service = ExtendedFieldService()
    transactions = TransactionService()
    transactions.replace_file_transactions("file-1", [transaction(transaction_summary="工资")])
    assert service.enrich_project("project-1") == 1
    assert service.enrich_project("project-1") == 0
    transactions.replace_file_transactions("file-2", [transaction("file-2", transaction_summary="货款")])
    assert service.enrich_project("project-1") == 1
    with get_duckdb_connection() as conn:
        categories = conn.execute("SELECT transaction_category FROM transactions ORDER BY source_file_id").fetchall()
    assert categories == [("工资/劳务",), ("经营往来",)]


def test_original_alias_mapping_preserves_first_nonempty_value():
    service = ExtendedFieldService()
    assert service._mapped_fields({"对方户名": "测试公司", "对方名称": "另一个名称"})["counterparty_name"] == "测试公司"
    assert service._transaction_category(10, None, None, "工资") == "工资/劳务"


def test_enrichment_repairs_only_invalid_legacy_category(databases):
    transactions = TransactionService()
    transactions.replace_file_transactions("file-1", [transaction(transaction_summary="工资")])
    service = ExtendedFieldService()
    service.enrich_project("project-1")
    with get_duckdb_connection() as conn:
        conn.execute("UPDATE transactions SET transaction_category='None'")
    assert service.enrich_project("project-1") == 1
    assert service.enrich_project("project-1") == 0
    with get_duckdb_connection() as conn:
        assert conn.execute("SELECT transaction_category, income_amount FROM transactions").fetchone() == ("工资/劳务", Decimal("20.01"))


@pytest.mark.parametrize("callback", ["finish", "fail", "update"])
def test_cancelled_task_is_terminal(databases, callback):
    service = TaskService()
    task_id = service.start("project-1", "batch_parse", detail={"source_file_ids": ["file-1"]})
    service.cancel(task_id)
    if callback == "update":
        service.update(task_id, 90, "still running")
    else:
        getattr(service, callback)(task_id, "late callback")
    task = service.get(task_id)
    assert task["status"] == "cancelled"
    assert json.loads(task["detail_json"])["source_file_ids"] == ["file-1"]


def test_search_keeps_entity_ids_and_ignores_deleted_projects(databases):
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('project-1', '测试项目', 'T1')")
        conn.execute("INSERT INTO project_people (id, project_id, person_name) VALUES ('person-1', 'project-1', '测试人员')")
        conn.execute("INSERT INTO project_companies (id, project_id, company_name) VALUES ('company-1', 'project-1', '测试公司')")
    service = SearchService()
    items = service.search(keyword="测试")["items"]
    assert {item["id"] for item in items if item["result_type"] != "transaction"} == {"project-1", "person-1", "company-1"}
    TransactionService().replace_file_transactions("file-1", [transaction()])
    with get_sqlite_connection() as conn:
        conn.execute("UPDATE projects SET status='deleted'")
    assert service.search()["items"] == []


def test_person_graph_loads_identity_once(databases, monkeypatch):
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('project-1', '测试项目', 'T1')")
        conn.execute("INSERT INTO project_people (id, project_id, person_name) VALUES ('person-1', 'project-1', '测试人员')")
        conn.execute("INSERT INTO project_accounts (id, project_id, account_number, account_name, owner_entity_type, owner_entity_id) VALUES ('account-1', 'project-1', '622200001111', '测试人员', 'person', 'person-1')")
    TransactionService().replace_file_transactions("file-1", [transaction(source_row=index) for index in range(1, 21)])
    service = GraphService()
    calls = []
    original = service._person_node

    def track(*args):
        calls.append(args)
        return original(*args)

    monkeypatch.setattr(service, "_person_node", track)
    result = service.build_project_graph("project-1", scope_type="person", scope_id="person-1", min_amount=0, min_count=1)
    assert len(calls) == 1
    assert result["edges"]


def test_statistics_and_drilldown_share_exclusions(databases, monkeypatch):
    rows = [
        transaction(counterparty_account="622200001111", counterparty_bank="同一银行"),
        transaction(source_row=2, counterparty_account="999999", counterparty_bank="同一银行"),
        transaction(source_row=3, counterparty_name="支付宝", counterparty_account="888888", counterparty_bank="同一银行"),
    ]
    TransactionService().replace_file_transactions("file-1", rows)
    calls = []
    from app.services.analysis_scope_service import analysis_scope_service
    original = analysis_scope_service.resolve

    def track(*args):
        calls.append(args)
        return original(*args)

    monkeypatch.setattr(analysis_scope_service, "resolve", track)
    result = statistics_service.field_statistics("project-1", "counterparty_bank")
    assert len(calls) == 1
    assert result["items"][0]["transaction_count"] == 1
    details = statistics_service.drilldown(
        "project-1", "project", None, "counterparty_bank", "同一银行",
        include_unknown=False, include_internal=False, include_platform=False,
    )
    assert details["total"] == 1
    assert details["items"][0]["transaction_id"] == rows[1].transaction_id


def test_money_summary_uses_exact_decimal_totals():
    items = [dict(transaction_count=1, income_amount="9999999999999999.99", expense_amount="0.01"),
             dict(transaction_count=1, income_amount="0.01", expense_amount="0.02")]
    summary = statistics_service._summary(items)
    assert summary["income_amount"] == "10000000000000000.00"
    assert summary["expense_amount"] == "0.03"


def test_export_filename_is_safe_for_windows_and_stays_in_export_directory(databases):
    from app.utils.export import export_path

    path = export_path('../../项目:编号/\\<>"|?*' + "长" * 200, "报告" * 100, "xlsx")
    assert path.parent == settings.exports_dir
    assert len(path.name.encode("utf-8")) <= 255
    assert not any(character in path.name for character in '<>:"/\\|?*')


def test_excel_preserves_source_text_instead_of_interpreting_formulas(tmp_path):
    from openpyxl import Workbook, load_workbook
    from app.utils.export import preserve_excel_text

    workbook = Workbook()
    workbook.active.append(["=1+1", "=HYPERLINK(\"https://example.test\")", "普通摘要", 10])
    preserve_excel_text(workbook)
    path = tmp_path / "export.xlsx"
    workbook.save(path)
    with path.open("rb") as source:
        restored = load_workbook(source)
        assert restored.active["A1"].value == "=1+1"
        assert restored.active["A1"].data_type == "s"
        assert restored.active["B1"].data_type == "s"
        assert restored.active["D1"].value == 10
        restored.close()


def test_pdf_paragraph_escapes_source_markup():
    from reportlab.lib.styles import getSampleStyleSheet
    from app.services.report_service import report_service

    paragraph = report_service._paragraph("<建设公司>&<账户>\n正常摘要", getSampleStyleSheet()["Normal"])
    assert paragraph.getPlainText() == "<建设公司>&<账户>正常摘要"


def test_risk_result_replacement_rolls_back_on_failure(databases, monkeypatch):
    from app.services.risk_service import risk_service

    with get_duckdb_connection() as conn:
        conn.execute("INSERT INTO risk_clues (id, project_id, rule_code, rule_name, risk_level, confidence) VALUES ('existing-risk', 'project-1', 'TEST', '测试', 'low', 0.5)")
    monkeypatch.setattr(risk_service._run_state, "pending_risks", [
        ["new-risk", "project-1", "TEST", "测试", "low", 0.5, '["account-1"]', '[]', '["tx-1"]', '{}', '{}']
    ], raising=False)
    monkeypatch.setattr(risk_service._run_state, "review_states", {}, raising=False)

    class FailingInsert:
        def __init__(self, conn):
            self.execute = conn.execute

        def executemany(self, *args):
            raise RuntimeError("write failed")

    @contextmanager
    def failing_connection(*, transaction=False):
        with get_duckdb_connection(transaction=transaction) as conn:
            yield FailingInsert(conn)

    monkeypatch.setattr("app.services.risk_service.get_duckdb_connection", failing_connection)
    with pytest.raises(RuntimeError, match="write failed"):
        risk_service._flush_pending_risks("project-1")
    with get_duckdb_connection() as conn:
        assert conn.execute("SELECT id FROM risk_clues").fetchall() == [("existing-risk",)]


def test_duplicate_rewriting_keeps_malformed_historical_references(databases):
    malformed = '[{"old": "tx-1"}]'
    with get_duckdb_connection() as conn:
        conn.execute("INSERT INTO risk_clues (id, project_id, rule_code, rule_name, risk_level, confidence, involved_transactions_json) VALUES ('risk-1', 'project-1', 'TEST', '测试', 'low', 0.5, ?)", [malformed])
        TransactionService()._rewrite_transaction_references(conn, "project-1", {"tx-1": "tx-new"})
        assert conn.execute("SELECT involved_transactions_json FROM risk_clues").fetchone()[0] == malformed


def test_project_statistics_database_failure_is_not_reported_as_zero(databases, monkeypatch):
    from app.services.project_service import project_service

    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('project-1', '测试项目', 'T1')")

    @contextmanager
    def unavailable_connection():
        raise RuntimeError("database unavailable")
        yield

    monkeypatch.setattr("app.services.project_service.get_duckdb_connection", unavailable_connection)
    with pytest.raises(RuntimeError, match="database unavailable"):
        project_service.list_projects()


def test_build_bundle_skips_dependency_directories_before_traversal(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parents[3] / "scripts/create_windows_build_bundle.py"
    spec = importlib.util.spec_from_file_location("audit_build_bundle", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = tmp_path / "apps"
    source.mkdir()
    (source / "app.py").write_text("pass", encoding="utf-8")
    for name in module.SKIP_DIRS:
        directory = source / name
        directory.mkdir()
        (directory / "ignored.py").write_text("pass", encoding="utf-8")
    (source / ".DS_Store").touch()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    monkeypatch.setattr(module, "SOURCE_ROOTS", (source,))
    assert module.included_files() == [source / "app.py"]
