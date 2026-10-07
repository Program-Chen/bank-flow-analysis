from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.entity_service import entity_service
from app.services.analysis_refresh_service import analysis_refresh_service


def _prepare_project(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")


def test_counterparty_intake_recognizes_government_organization(tmp_path, monkeypatch) -> None:
    _prepare_project(tmp_path, monkeypatch)

    parsed = entity_service.parse_text(
        "p1",
        "交易对手：演示镇财政所，账号：2039000000000000000001，开户行：贵州农村商业联合银行",
    )

    organization = parsed["result"]["companies"][0]
    account = parsed["result"]["accounts"][0]
    assert organization["name"] == "演示镇财政所"
    assert organization["organization_type"] == "government"
    assert parsed["result"]["people"] == []
    assert account["account_name"] == organization["name"]
    assert account["owner_entity_type"] == "company"
    assert account["bank_name"] == "贵州农村商业联合银行"


def test_counterparty_intake_recognizes_bank_branch_as_organization(tmp_path, monkeypatch) -> None:
    _prepare_project(tmp_path, monkeypatch)

    parsed = entity_service.parse_text(
        "p1",
        "交易对手：中国农业银行股份有限公司演示支行，账号：23100000000000001，开户行：中国农业银行股份有限公司演示支行",
    )

    assert parsed["result"]["people"] == []
    assert parsed["result"]["companies"][0]["name"] == "中国农业银行股份有限公司演示支行"
    assert parsed["result"]["companies"][0]["organization_type"] == "company"
    assert parsed["result"]["accounts"][0]["owner_entity_type"] == "company"


def test_confirmed_counterparty_keeps_pending_ownership_link(tmp_path, monkeypatch) -> None:
    _prepare_project(tmp_path, monkeypatch)
    parsed = entity_service.parse_text(
        "p1",
        "交易对手：演示镇财政所，账号：2039000000000000000001，开户行：贵州农村商业联合银行",
    )

    result = entity_service.confirm("p1", {"batch_id": parsed["batch_id"], "result": parsed["result"]})

    assert result["inserted"]["companies"] == 1
    assert result["inserted"]["accounts"] == 1
    with get_sqlite_connection() as conn:
        organization = conn.execute(
            "SELECT id, organization_type, verification_status FROM project_companies WHERE project_id = 'p1'"
        ).fetchone()
        account = conn.execute(
            "SELECT account_name, bank_name, owner_entity_type, owner_entity_id, verification_status FROM project_accounts WHERE project_id = 'p1'"
        ).fetchone()
    assert organization["organization_type"] == "government"
    assert organization["verification_status"] == "pending"
    assert account["account_name"] == "演示镇财政所"
    assert account["owner_entity_type"] == "company"
    assert account["owner_entity_id"] == organization["id"]
    assert account["verification_status"] == "pending"
    state = analysis_refresh_service.get_state("p1")
    assert state["status"] == "stale"
    assert state["data_version"] == 1
    assert state["last_reason"] == f"自然语言主体建档确认：{parsed['batch_id']}"


def test_counterparty_intake_reuses_account_when_input_is_existing_card_alias(tmp_path, monkeypatch) -> None:
    _prepare_project(tmp_path, monkeypatch)
    with get_sqlite_connection() as conn:
        conn.execute(
            """INSERT INTO project_accounts
               (id, project_id, account_name, account_number, card_number, verification_status)
               VALUES ('a1', 'p1', '张三', 'INTERNAL-001', '6222-0001', 'verified')"""
        )

    result = entity_service.confirm("p1", {
        "batch_id": None,
        "result": {
            "people": [], "companies": [], "relations": [],
            "accounts": [{
                "account_number": "6222 0001", "account_name": "张三",
                "bank_name": "测试银行", "verification_status": "pending",
            }],
        },
    })

    with get_sqlite_connection() as conn:
        rows = conn.execute(
            "SELECT id, account_number, card_number, bank_name FROM project_accounts WHERE project_id = 'p1'"
        ).fetchall()
    assert result["inserted"]["accounts"] == 0
    assert len(rows) == 1
    assert rows[0]["id"] == "a1"
    assert rows[0]["bank_name"] == "测试银行"
