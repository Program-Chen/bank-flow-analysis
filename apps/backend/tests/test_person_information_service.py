from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.entity_service import entity_service


def test_person_profile_collects_accounts_relations_and_updates(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES ('p1', '测试项目', 'P1')")
        conn.execute(
            "INSERT INTO project_people (id, project_id, person_name, verification_status) VALUES ('u1', 'p1', '张某', 'pending')"
        )
        conn.execute(
            """INSERT INTO project_accounts
               (id, project_id, account_name, account_number, owner_entity_type, owner_entity_id, verification_status)
               VALUES ('a1', 'p1', '张某', '621234', 'person', 'u1', 'verified')"""
        )
        conn.execute(
            """INSERT INTO entity_relations
               (id, project_id, subject_id, subject_text, relation_type, target_text, verification_status, source_text)
               VALUES ('r1', 'p1', 'u1', '张某', '实际控制', '测试公司', 'pending', '询问笔录第3页')"""
        )

    updated = entity_service.update_person_profile(
        "p1", "u1", {
            "aliases": "老张、张总", "work_unit": "测试公司", "job_title": "负责人",
            "case_role": "被调查人", "fund_role": "资金接收人", "is_public_official": True,
            "verification_status": "verified", "source_type": "询问笔录", "source_text": "第3页",
        },
    )

    assert updated["person"]["aliases"] == ["老张", "张总"]
    assert updated["person"]["is_public_official"] == 1
    assert updated["summary"] == {
        "account_count": 1, "verified_account_count": 1, "relation_count": 1, "pending_count": 1,
    }
    assert updated["accounts"][0]["account_number"] == "621234"
    assert updated["information_sources"][0]["source_type"] == "询问笔录"

    relation = entity_service.update_relation("p1", "r1", {
        "relation_type": "实际控制",
        "valid_from": "2024-01-01",
        "valid_to": "2025-12-31",
        "confidence": 0.9,
        "verification_status": "verified",
        "source_text": "工商资料及询问笔录相互印证",
    })
    assert relation["valid_from"] == "2024-01-01"
    assert relation["valid_to"] == "2025-12-31"
    assert relation["confidence"] == 0.9
    assert relation["verification_status"] == "verified"

    import pytest
    with pytest.raises(ValueError, match="开始日期不能晚于结束日期"):
        entity_service.update_relation("p1", "r1", {
            "valid_from": "2026-01-01",
            "valid_to": "2025-01-01",
        })

    run_sqlite_migrations()
