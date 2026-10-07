import pytest

from app.core.config import settings
from app.db.duckdb import get_duckdb_connection, run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.algorithm_service import algorithm_service
from app.services.risk_service import risk_service


PROJECT_ID = "risk-review-lifecycle"
DETECTORS = (
    "_run_scatter_in_concentrated_out",
    "_run_high_frequency_integer",
    "_run_periodic_transactions",
    "_run_sudden_active",
    "_run_split_transactions",
    "_run_rapid_zero_balance",
    "_run_batch_counterparty_transfers",
    "_run_same_day_cash_in_out",
    "_run_small_test_then_large",
    "_run_robust_amount_anomaly",
    "_run_fan_in_out",
    "_run_return_flow",
    "_run_public_fund_attention",
)


def _setup(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '风险复核生命周期', 'RISK-LIFE')",
            (PROJECT_ID,),
        )
    monkeypatch.setattr(
        algorithm_service,
        "build_profiles",
        lambda project_id: {"account_count": 0, "feature_version": "test"},
    )
    for name in DETECTORS:
        monkeypatch.setattr(risk_service, name, lambda project_id, params: 0)


def _emit_quick_risk(monkeypatch, transactions: list[str]) -> None:
    def emit(project_id: str, params: dict) -> int:
        risk_service._insert_risk(
            project_id=project_id,
            rule_code="QUICK_IN_OUT",
            rule_name="快进快出",
            risk_level="high",
            confidence=0.9,
            accounts=["6222000000000001"],
            counterparties=["测试交易对手"],
            transactions=transactions,
            params=params,
            detail={"trigger": "测试风险"},
        )
        return 1

    monkeypatch.setattr(risk_service, "_run_quick_in_out", emit)


def test_review_is_preserved_only_when_evidence_is_unchanged(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    _emit_quick_risk(monkeypatch, ["tx-1"])

    risk_service.run_rules(PROJECT_ID)
    original = risk_service.list_risks(PROJECT_ID)[0]
    risk_service.update_review(PROJECT_ID, original["id"], "reviewed", "已核对原始凭证")

    risk_service.run_rules(PROJECT_ID)
    unchanged = risk_service.list_risks(PROJECT_ID)[0]
    assert unchanged["id"] == original["id"]
    assert unchanged["review_status"] == "reviewed"
    assert unchanged["review_conclusion"] == "已核对原始凭证"

    _emit_quick_risk(monkeypatch, ["tx-1", "tx-2"])
    risk_service.run_rules(PROJECT_ID)
    changed = risk_service.list_risks(PROJECT_ID)[0]
    assert changed["id"] != original["id"]
    assert changed["review_status"] == "pending"
    assert changed["review_conclusion"] is None


def test_failed_recalculation_keeps_last_successful_risks(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    _emit_quick_risk(monkeypatch, ["tx-before-failure"])
    risk_service.run_rules(PROJECT_ID)
    original = risk_service.list_risks(PROJECT_ID)[0]

    def fail(project_id: str, params: dict) -> int:
        raise RuntimeError("detector failed")

    monkeypatch.setattr(risk_service, "_run_quick_in_out", fail)
    with pytest.raises(RuntimeError, match="detector failed"):
        risk_service.run_rules(PROJECT_ID)

    with get_duckdb_connection() as conn:
        rows = conn.execute(
            "SELECT id, involved_transactions_json FROM risk_clues WHERE project_id = ?",
            [PROJECT_ID],
        ).fetchall()
    assert rows == [(original["id"], '["tx-before-failure"]')]
    assert not hasattr(risk_service._run_state, "pending_risks")


def test_exclusion_applies_to_same_evidence_not_future_transactions(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    _emit_quick_risk(monkeypatch, ["tx-excluded"])
    risk_service.run_rules(PROJECT_ID)
    original = risk_service.list_risks(PROJECT_ID)[0]
    risk_service.update_review(PROJECT_ID, original["id"], "excluded", "已有合同和验收材料")

    with get_sqlite_connection() as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM risk_suppressions WHERE project_id = ?", (PROJECT_ID,)
        ).fetchone()[0] == 0
        log = conn.execute(
            """SELECT action_type, detail_json FROM operation_logs
               WHERE project_id = ? AND target_id = ? ORDER BY created_at DESC LIMIT 1""",
            (PROJECT_ID, original["id"]),
        ).fetchone()
    assert log["action_type"] == "CLUE_REVIEWED"
    assert "已有合同和验收材料" not in log["detail_json"]

    risk_service.run_rules(PROJECT_ID)
    unchanged = risk_service.list_risks(PROJECT_ID)[0]
    assert unchanged["review_status"] == "excluded"
    assert unchanged["review_conclusion"] == "已有合同和验收材料"

    _emit_quick_risk(monkeypatch, ["tx-excluded", "tx-new-evidence"])
    risk_service.run_rules(PROJECT_ID)
    changed = risk_service.list_risks(PROJECT_ID)[0]
    assert changed["review_status"] == "pending"
    assert changed["review_conclusion"] is None


def test_default_risk_reader_tolerates_wrong_historical_json_types(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    with get_duckdb_connection() as conn:
        conn.execute(
            """
            INSERT INTO risk_clues (
                id, project_id, rule_code, rule_name, risk_level, confidence,
                involved_accounts_json, involved_counterparties_json,
                involved_transactions_json, rule_params_json, calculation_detail_json,
                review_status
            ) VALUES (
                'dirty-risk', ?, 'QUICK_IN_OUT', '快进快出', 'high', 0.9,
                '"6222000000000001"', '{"bad": true}', '"tx-dirty"',
                '[]', '"not-an-object"', 'pending'
            )
            """,
            [PROJECT_ID],
        )

    risks = risk_service.list_risks(PROJECT_ID)

    assert len(risks) == 1
    assert risks[0]["involved_accounts"] == ["6222000000000001"]
    assert risks[0]["involved_counterparties"] == []
    assert risks[0]["involved_transactions"] == ["tx-dirty"]
    assert risks[0]["rule_params"] == {}
    assert risks[0]["calculation_detail"] == {"occurrence_count": 1}

    reviewed = risk_service.update_review(PROJECT_ID, "dirty-risk", "reviewed", "历史记录已核对")
    assert reviewed["review_status"] == "reviewed"
