from app.core.config import settings
from app.db.duckdb import get_duckdb_connection, run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.analysis_scope_service import analysis_scope_service
from app.services.analysis_service import analysis_service
from app.services.graph_service import graph_service
from app.services.statistics_service import statistics_service
from app.services.transaction_service import transaction_service


def _prepare_scope_data(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '范围测试', 'SCOPE-1')")
        conn.execute(
            "INSERT INTO project_people (id, project_id, person_name, aliases) VALUES ('person-1', 'p1', '张三', '[\"老张\"]')"
        )
        conn.execute(
            "INSERT INTO project_companies (id, project_id, company_name, short_name) VALUES ('company-1', 'p1', '测试建设有限公司', '测试建设')"
        )
        conn.executemany(
            """INSERT INTO project_accounts
               (id, project_id, account_name, account_number, card_number, owner_entity_type, owner_entity_id)
               VALUES (?, 'p1', ?, ?, ?, ?, ?)""",
            [
                ("a1", "张三", "INTERNAL-001", "6222-0001", "person", "person-1"),
                ("a2", "张三", "INTERNAL-002", "6222-0002", "person", "person-1"),
                ("a3", "测试建设有限公司", "COMPANY-001", "6211-0001", "company", "company-1"),
            ],
        )
    with get_duckdb_connection() as conn:
        conn.executemany(
            """INSERT INTO transactions
               (transaction_id, project_id, source_file_id, account_name, account_number, card_number,
                transaction_date, income_amount, expense_amount, verification_status)
               VALUES (?, 'p1', 'source-1', ?, ?, ?, '2026-01-01', ?, ?, 'auto_pass')""",
            [
                ("t1", "张三", "INTERNAL-001", "62220001", 100, 0),
                ("t2", "张三", "INTERNAL-002", "62220002", 0, 50),
                ("t3", "测试建设有限公司", "COMPANY-001", "62110001", 200, 0),
            ],
        )


def test_person_scope_is_shared_by_statistics_counterparty_and_graph(tmp_path, monkeypatch) -> None:
    _prepare_scope_data(tmp_path, monkeypatch)

    scope = analysis_scope_service.resolve("p1", "person", "person-1")
    counterparty_accounts = analysis_service._counterparty_scope_accounts("p1", "person", "person-1")
    graph_accounts = graph_service._scope_accounts("p1", "person", "person-1")
    statistics_identity = statistics_service._scope_identity("p1", "person", "person-1")

    expected = {"INTERNAL001", "62220001", "INTERNAL002", "62220002"}
    assert set(scope.accounts) == expected
    assert counterparty_accounts == (expected, expected)
    assert graph_accounts[:2] == (expected, expected)
    assert statistics_identity[0] == expected
    assert {"张三", "老张"}.issubset(statistics_identity[1])


def test_organization_and_account_aliases_use_the_same_scope_contract(tmp_path, monkeypatch) -> None:
    _prepare_scope_data(tmp_path, monkeypatch)

    organization = analysis_scope_service.resolve("p1", "organization", "company-1")
    selected_card = analysis_scope_service.resolve("p1", "account", "6222-0001")
    where, params, _ = analysis_scope_service.transaction_where("p1", "account", "6222-0001")

    assert set(organization.accounts) == {"COMPANY001", "62110001"}
    assert organization.label == "测试建设有限公司的全部账户"
    assert set(selected_card.accounts) == {"INTERNAL001", "62220001"}
    assert set(selected_card.internal_accounts) == {"INTERNAL001", "62220001", "INTERNAL002", "62220002"}
    assert "account_number" in where and "card_number" in where
    assert "REGEXP_REPLACE" not in where
    with get_duckdb_connection() as conn:
        rows = conn.execute(f"SELECT transaction_id FROM transactions WHERE {where} ORDER BY transaction_id", params).fetchall()
    assert rows == [("t1",)]
    assert transaction_service.browse_transactions("p1", "6222-0001")["total"] == 1
    assert analysis_service.account_monthly_trend("p1", "6222-0001")[0]["transaction_count"] == 1


def test_counterparty_card_number_is_shared_by_rankings_statistics_and_graph(tmp_path, monkeypatch) -> None:
    _prepare_scope_data(tmp_path, monkeypatch)
    with get_duckdb_connection() as conn:
        conn.execute(
            """UPDATE transactions
               SET counterparty_name = '李四', counterparty_account = NULL,
                   counterparty_card_number = '7000-0001', counterparty_bank = '测试银行'
               WHERE transaction_id = 't1'"""
        )

    rankings = analysis_service.counterparty_rankings(
        "p1", scope_type="account", scope_id="6222-0001"
    )
    statistics = statistics_service.field_statistics(
        "p1", "counterparty_account", scope_type="account", scope_id="6222-0001"
    )
    graph = graph_service.build_project_graph(
        "p1", scope_type="account", scope_id="6222-0001", min_amount=0, min_count=1
    )

    assert rankings[0]["counterparty_account"] == "70000001"
    assert statistics["items"][0]["value"] == "70000001"
    assert any(node.get("properties", {}).get("counterparty_account") == "70000001" for node in graph["nodes"])


def test_account_alias_metadata_and_profile_are_shared_across_analysis_services(tmp_path, monkeypatch) -> None:
    _prepare_scope_data(tmp_path, monkeypatch)
    with get_duckdb_connection() as conn:
        conn.execute(
            """INSERT INTO transactions
               (transaction_id, project_id, source_file_id, account_name, account_number, card_number,
                transaction_date, income_amount, expense_amount, verification_status)
               VALUES ('t4', 'p1', 'source-2', '张三', 'CHANNEL-INTERNAL', '62220001',
                       '2026-01-02', 25, 0, 'auto_pass')"""
        )

    registry = analysis_service._counterparty_registry("p1")
    graph_metadata = graph_service._account_metadata("p1")
    profile = analysis_service.account_profile("p1", "6222-0001")
    person_summary = next(item for item in analysis_service.person_summaries("p1") if item["person_id"] == "person-1")

    assert registry["accounts"]["INTERNAL001"]["id"] == "person-1"
    assert registry["accounts"]["62220001"]["id"] == "person-1"
    assert graph_metadata["INTERNAL001"]["owner_name"] == "张三"
    assert graph_metadata["62220001"]["owner_name"] == "张三"
    assert profile["exists"] is True
    assert profile["transaction_count"] == 2
    assert profile["total_income"] == "125.00"
    assert person_summary["transaction_count"] == 3
    assert person_summary["external_income"] == "125.00"


def test_project_scope_does_not_treat_different_people_as_one_internal_owner(tmp_path, monkeypatch) -> None:
    _prepare_scope_data(tmp_path, monkeypatch)

    scope = analysis_scope_service.resolve("p1", "project")

    assert len(scope.accounts) == 6
    assert scope.internal_accounts == frozenset()
    # 统计项目内对手时仍可用全部已导入账户排除重复的内部流水。
    assert statistics_service._scope_identity("p1", "project", None)[0] == set(scope.accounts)
