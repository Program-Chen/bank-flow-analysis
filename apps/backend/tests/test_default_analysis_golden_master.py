import hashlib
import json
import os
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from app.core.config import settings
from app.db.duckdb import get_duckdb_connection, run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.algorithm_service import algorithm_service
from app.services.analysis_service import analysis_service
from app.services.flow_service import FlowService
from app.services.risk_service import risk_service


PROJECT_ID = "golden-default-project"
FIXTURE_PATH = Path(__file__).parent / "fixtures" / "golden_master" / "default_analysis_v1.json"
ACCOUNT_A = "6222000000000001"
ACCOUNT_B = "6222000000000002"
ACCOUNT_C = "6222000000000003"


def _insert_transaction(
    transaction_id: str,
    account_number: str,
    transaction_date: str,
    transaction_time: str,
    income: float,
    expense: float,
    counterparty_name: str,
    counterparty_account: str,
    summary: str,
    source_row: int,
) -> None:
    with get_duckdb_connection() as conn:
        conn.execute(
            """
            INSERT INTO transactions (
                transaction_id, project_id, source_file_id, source_row,
                account_name, account_number, bank_name, transaction_date,
                transaction_time, income_amount, expense_amount, transaction_amount,
                balance, counterparty_name, counterparty_account,
                transaction_summary, extraction_confidence, verification_status
            ) VALUES (?, ?, 'golden-source', ?, ?, ?, '测试银行', ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.98, 'auto_pass')
            """,
            [
                transaction_id,
                PROJECT_ID,
                source_row,
                f"测试户-{account_number}",
                account_number,
                transaction_date,
                transaction_time,
                income,
                expense,
                max(income, expense),
                500000 + income - expense,
                counterparty_name,
                counterparty_account,
                summary,
            ],
        )


def _seed_default_analysis_case() -> None:
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '默认分析回归样本', 'GM-DEFAULT-V1')",
            (PROJECT_ID,),
        )
        conn.execute(
            """
            INSERT INTO project_people (id, project_id, person_name, verification_status, source_type)
            VALUES ('golden-person', ?, '测试人员甲', 'verified', 'golden_master')
            """,
            (PROJECT_ID,),
        )
        for account in (ACCOUNT_A, ACCOUNT_B, ACCOUNT_C):
            conn.execute(
                """
                INSERT INTO project_accounts (
                    id, project_id, account_name, account_number, bank_name,
                    account_type, owner_entity_type, owner_entity_id, verification_status
                ) VALUES (?, ?, ?, ?, '测试银行', 'bank_account', 'person', 'golden-person', 'verified')
                """,
                (f"account-{account}", PROJECT_ID, f"测试户-{account}", account),
            )

    rows = [
        ("fund-in", ACCOUNT_A, "2024-01-01", "09:00:00", 120000, 0, "测试市财政局", "9900000000000001", "乡村振兴专项资金", 1),
        ("a-to-b", ACCOUNT_A, "2024-01-01", "10:00:00", 0, 90000, "测试承包商", ACCOUNT_B, "工程款", 2),
        ("a-to-c", ACCOUNT_A, "2024-01-02", "10:00:00", 0, 10000, "测试收款人", ACCOUNT_C, "转账", 3),
        ("b-from-a", ACCOUNT_B, "2024-01-01", "10:00:00", 90000, 0, "测试户甲", ACCOUNT_A, "工程款", 4),
        ("b-to-related", ACCOUNT_B, "2024-01-02", "11:00:00", 0, 80000, "关联人员", "6222000000000004", "转账", 5),
        ("b-return-a", ACCOUNT_B, "2024-01-03", "11:00:00", 0, 60000, "测试户甲", ACCOUNT_A, "退回款", 6),
        ("salary-01", ACCOUNT_A, "2024-01-15", "09:00:00", 20000, 0, "测试单位", "9900000000000002", "工资", 7),
        ("salary-02", ACCOUNT_A, "2024-02-15", "09:00:00", 20000, 0, "测试单位", "9900000000000002", "工资", 8),
        ("salary-03", ACCOUNT_A, "2024-03-15", "09:00:00", 20000, 0, "测试单位", "9900000000000002", "工资", 9),
        ("salary-04", ACCOUNT_A, "2024-04-15", "09:00:00", 20000, 0, "测试单位", "9900000000000002", "工资", 10),
        ("c-in-1", ACCOUNT_C, "2024-05-01", "09:00:00", 20000, 0, "付款人一", "9900000000000011", "项目款", 11),
        ("c-in-2", ACCOUNT_C, "2024-05-02", "09:00:00", 20000, 0, "付款人二", "9900000000000012", "项目款", 12),
        ("c-in-3", ACCOUNT_C, "2024-05-03", "09:00:00", 20000, 0, "付款人三", "9900000000000013", "项目款", 13),
        ("c-out", ACCOUNT_C, "2024-05-04", "10:00:00", 0, 52000, "集中收款方", "9900000000000014", "转账", 14),
        ("a-batch-1", ACCOUNT_A, "2024-06-01", "09:01:00", 0, 12000, "批量一", "9900000000000021", "转账", 15),
        ("a-batch-2", ACCOUNT_A, "2024-06-01", "09:02:00", 0, 12000, "批量二", "9900000000000022", "转账", 16),
        ("a-batch-3", ACCOUNT_A, "2024-06-01", "09:03:00", 0, 12000, "批量三", "9900000000000023", "转账", 17),
        ("a-batch-4", ACCOUNT_A, "2024-06-01", "09:04:00", 0, 12000, "批量四", "9900000000000024", "转账", 18),
        ("a-batch-5", ACCOUNT_A, "2024-06-01", "09:05:00", 0, 12000, "批量五", "9900000000000025", "转账", 19),
    ]
    for row in rows:
        _insert_transaction(*row)


def _stable(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, dict):
        return {key: _stable(value[key]) for key in sorted(value)}
    if isinstance(value, (list, tuple)):
        return [_stable(item) for item in value]
    return value


def _risk_snapshot(risks: list[dict]) -> list[dict]:
    level_rank = {"critical": 4, "high": 3, "medium": 2, "low": 1}
    items = [
        {
            "rule_code": item["rule_code"],
            "risk_level": item["risk_level"],
            "confidence": round(float(item["confidence"] or 0), 4),
            "accounts": sorted(item.get("involved_accounts") or []),
            "counterparties": sorted(item.get("involved_counterparties") or []),
            "transactions": sorted(item.get("involved_transactions") or []),
        }
        for item in risks
    ]
    return sorted(
        items,
        key=lambda item: (
            -level_rank.get(item["risk_level"], 0),
            -item["confidence"],
            item["rule_code"],
            item["accounts"],
        ),
    )


def _profile_snapshot() -> list[dict]:
    fields = (
        "account_number",
        "transaction_count",
        "active_days",
        "total_income",
        "total_expense",
        "rapid_out_ratio",
        "rule_risk_score",
        "behavior_risk_score",
        "graph_risk_score",
        "temporal_risk_score",
        "data_quality_score",
        "fused_risk_score",
        "risk_level",
    )
    return [_stable({field: item.get(field) for field in fields}) for item in algorithm_service.list_profiles(PROJECT_ID)]


def _flow_snapshot() -> dict:
    result = FlowService().trace_multi_level(
        PROJECT_ID,
        "fund-in",
        window_days=3,
        max_depth=3,
        direction="destination",
    )
    assert result is not None
    paths = []
    for item in result.get("paths") or []:
        flow = item.get("outflow") or item.get("inflow") or {}
        paths.append(
            {
                "level": item.get("level"),
                "transaction_id": flow.get("transaction_id"),
                "account_number": flow.get("account_number"),
                "counterparty_account": flow.get("counterparty_account"),
                "amount": flow.get("expense_amount") or flow.get("income_amount"),
            }
        )
    return _stable(
        {
            "direction": result.get("direction"),
            "source_amount": result.get("source_amount"),
            "first_level_amount": result.get("first_level_amount"),
            "first_level_ratio": result.get("first_level_ratio"),
            "paths": paths,
        }
    )


def _account_snapshot() -> list[dict]:
    fields = (
        "account_number",
        "start_date",
        "end_date",
        "total_income",
        "total_expense",
        "net_income",
        "transaction_count",
        "active_days",
        "max_income",
        "max_expense",
    )
    return [_stable({field: item.get(field) for field in fields}) for item in analysis_service.account_summaries(PROJECT_ID)]


def _build_snapshot() -> dict:
    run_result = risk_service.run_rules(PROJECT_ID)
    risks = risk_service.list_risks(PROJECT_ID)
    risk_rows = _risk_snapshot(risks)
    accounts = _account_snapshot()
    payload = {
        "schema_version": 1,
        "analysis_mode": "DEFAULT_ANALYSIS",
        "fixture": "synthetic_default_analysis_v1",
        "run_summary": {
            key: run_result[key]
            for key in sorted(run_result)
            if key not in {"params"}
        },
        "rule_hit_counts": dict(sorted(Counter(item["rule_code"] for item in risk_rows).items())),
        "risk_ranking": risk_rows,
        "fund_path": _flow_snapshot(),
        "account_profiles": _profile_snapshot(),
        "account_summaries": accounts,
        "report_summary": {
            "project_name": "默认分析回归样本",
            "account_count": len(accounts),
            "transaction_count": sum(item["transaction_count"] for item in accounts),
            "risk_count": len(risk_rows),
            "risk_rules": [item["rule_code"] for item in risk_rows],
            "evidence_transaction_ids": sorted({tx for item in risk_rows for tx in item["transactions"]}),
        },
    }
    canonical = json.dumps(_stable(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    payload["stable_hash"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return _stable(payload)


def test_default_analysis_matches_golden_master(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    _seed_default_analysis_case()

    actual = _build_snapshot()
    if os.getenv("UPDATE_GOLDEN_MASTER") == "1":
        FIXTURE_PATH.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE_PATH.write_text(
            json.dumps(actual, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    assert FIXTURE_PATH.exists(), "Golden Master不存在；先审核输出，再显式设置UPDATE_GOLDEN_MASTER=1生成"
    expected = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert actual == expected
