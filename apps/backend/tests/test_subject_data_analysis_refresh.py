from app.core.config import settings
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.db.duckdb import run_duckdb_migrations
from app.services.analysis_refresh_service import analysis_refresh_service
from app.services.entity_service import entity_service
from app.services.subject_profile_service import subject_profile_service


PROJECT_ID = "subject-data-refresh-project"
PERSON_ID = "subject-data-person"
RELATED_PERSON_ID = "subject-data-related"
RELATION_ID = "subject-data-relation"


def _setup(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '主体资料刷新测试', 'SUBJECT-REFRESH')",
            (PROJECT_ID,),
        )
        conn.execute(
            "INSERT INTO project_people (id, project_id, person_name) VALUES (?, ?, '主要对象')",
            (PERSON_ID, PROJECT_ID),
        )
        conn.execute(
            "INSERT INTO project_people (id, project_id, person_name) VALUES (?, ?, '关联人员')",
            (RELATED_PERSON_ID, PROJECT_ID),
        )
        conn.execute(
            """
            INSERT INTO entity_relations (
                id, project_id, subject_type, subject_id, subject_text,
                relation_type, target_type, target_id, target_text, verification_status
            ) VALUES (?, ?, 'person', ?, '主要对象', '亲属', 'person', ?, '关联人员', 'pending')
            """,
            (RELATION_ID, PROJECT_ID, PERSON_ID, RELATED_PERSON_ID),
        )


def test_subject_data_changes_each_advance_analysis_version_once(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)

    entity_service.update_person_profile(
        PROJECT_ID, PERSON_ID, {"job_title": "项目负责人", "verification_status": "verified"},
    )
    first = analysis_refresh_service.get_state(PROJECT_ID)
    assert first["status"] == "stale"
    assert first["data_version"] == 1
    assert first["last_reason"] == f"人员信息更新：{PERSON_ID}"

    entity_service.update_relation(
        PROJECT_ID, RELATION_ID, {"verification_status": "verified", "confidence": 0.95},
    )
    second = analysis_refresh_service.get_state(PROJECT_ID)
    assert second["data_version"] == 2
    assert second["last_reason"] == f"主体关系更新：{RELATION_ID}"

    subject_profile_service.save_profile(PROJECT_ID, PERSON_ID, {
        "subject_type": "GOVERNMENT_LEADER",
        "position_name": "分管项目负责人",
        "role_start_date": "2024-01-01",
        "role_end_date": "2025-12-31",
        "public_duty_status": "confirmed",
        "related_person_ids": [RELATED_PERSON_ID],
        "controlled_account_ids": [],
        "controlled_company_ids": [],
        "verification_status": "verified",
        "authorities": [{
            "authority_tag": "PROJECT_APPROVAL",
            "valid_from": "2024-01-01",
            "valid_to": "2025-12-31",
            "verification_status": "verified",
        }],
        "resources": [{
            "resource_tag": "PROJECT_FUNDS",
            "valid_from": "2024-01-01",
            "valid_to": "2025-12-31",
            "verification_status": "verified",
        }],
        "duty_events": [],
    })
    third = analysis_refresh_service.get_state(PROJECT_ID)
    assert third["data_version"] == 3
    assert third["last_reason"] == f"主体身份与职权画像更新：{PERSON_ID}"


def test_invalid_relation_change_does_not_mark_analysis_stale(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)

    try:
        entity_service.update_relation(
            PROJECT_ID, RELATION_ID, {"valid_from": "2026-01-01", "valid_to": "2025-01-01"},
        )
    except ValueError:
        pass

    assert analysis_refresh_service.get_state(PROJECT_ID)["status"] == "current"


def test_entity_merge_and_undo_each_advance_analysis_version_once(tmp_path, monkeypatch) -> None:
    _setup(tmp_path, monkeypatch)

    merged = entity_service.merge_entities(
        PROJECT_ID, "person", RELATED_PERSON_ID, PERSON_ID,
    )
    after_merge = analysis_refresh_service.get_state(PROJECT_ID)
    assert after_merge["status"] == "stale"
    assert after_merge["data_version"] == 1
    assert after_merge["last_reason"] == f"主体合并：{merged['history_id']}"

    entity_service.undo_merge(PROJECT_ID, merged["history_id"])
    after_undo = analysis_refresh_service.get_state(PROJECT_ID)
    assert after_undo["data_version"] == 2
    assert after_undo["last_reason"] == f"撤销主体合并：{merged['history_id']}"
