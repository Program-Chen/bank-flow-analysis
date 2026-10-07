from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.entity_service import entity_service


def test_rejected_owner_is_recorded_and_can_be_reassigned(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")
        conn.execute("INSERT INTO project_people (id, project_id, person_name) VALUES ('old', 'p1', '错误人员')")
        conn.execute("INSERT INTO project_people (id, project_id, person_name) VALUES ('new', 'p1', '正确人员')")
        conn.execute(
            """INSERT INTO project_accounts
               (id, project_id, account_name, account_number, owner_entity_type, owner_entity_id, verification_status)
               VALUES ('a1', 'p1', '错误人员', '621234', 'person', 'old', 'pending')"""
        )

    rejected = entity_service.update_account_ownership(
        "p1", "a1", decision="exclude", excluded_owner_entity_type="person",
        excluded_owner_entity_id="old", reason="原始材料核实不属于该人员",
    )
    assert rejected["verification_status"] == "rejected"
    with get_sqlite_connection() as conn:
        account = conn.execute("SELECT * FROM project_accounts WHERE id = 'a1'").fetchone()
        exclusion = conn.execute("SELECT * FROM account_ownership_exclusions WHERE account_id = 'a1'").fetchone()
    assert account["owner_entity_id"] is None
    assert exclusion["owner_entity_id"] == "old"

    reassigned = entity_service.update_account_ownership(
        "p1", "a1", decision="reassign", owner_entity_type="person", owner_entity_id="new",
        excluded_owner_entity_type="person", excluded_owner_entity_id="old",
        valid_from="2024-01-01", valid_to="2025-12-31", confidence=0.95,
        source_text="银行开户资料及本人陈述相互印证",
    )
    assert reassigned["owner_entity_id"] == "new"
    assert reassigned["verification_status"] == "verified"
    assert reassigned["valid_from"] == "2024-01-01"
    with get_sqlite_connection() as conn:
        evidence = conn.execute(
            "SELECT * FROM account_ownership_evidence WHERE account_id = 'a1' AND link_type = 'manual_verification'"
        ).fetchone()
    assert evidence["owner_entity_id"] == "new"
    assert evidence["valid_to"] == "2025-12-31"
    assert evidence["confidence"] == 0.95

    import pytest
    with pytest.raises(ValueError, match="开始日期不能晚于结束日期"):
        entity_service.update_account_ownership(
            "p1", "a1", decision="confirm", owner_entity_type="person", owner_entity_id="new",
            valid_from="2026-01-01", valid_to="2025-01-01",
        )

    run_sqlite_migrations()
