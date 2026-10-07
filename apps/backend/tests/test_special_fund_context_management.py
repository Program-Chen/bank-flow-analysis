from app.core.config import settings
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.special_fund_context_service import special_fund_context_service
from app.services.analysis_refresh_service import analysis_refresh_service
import pytest


PROJECT_ID = "special-fund-context-project"


def _setup(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '专项资金背景测试', 'SF-CONTEXT')",
            (PROJECT_ID,),
        )


def test_special_fund_context_can_be_created_updated_and_removed(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    created = special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "农村公路建设专项资金",
        "fund_type": "PROJECT_CONSTRUCTION_FUNDS",
        "fund_source": "测试县财政局",
        "data_completeness": 0.5,
        "verification_status": "pending",
    })
    assert special_fund_context_service.status(PROJECT_ID)["status"] == "INSUFFICIENT_DATA"

    updated = special_fund_context_service.save(PROJECT_ID, {
        **created,
        "allocation_batch_id": "测试财建〔2025〕1号",
        "allocation_amount": 500000,
        "fund_purpose": "农村公路建设",
        "restricted_use": "不得用于日常办公支出",
        "data_completeness": 0.85,
        "verification_status": "verified",
    })
    assert updated["id"] == created["id"]
    assert special_fund_context_service.status(PROJECT_ID)["status"] == "APPLICABLE"

    special_fund_context_service.delete(PROJECT_ID, created["id"])
    assert special_fund_context_service.list(PROJECT_ID) == []
    assert special_fund_context_service.status(PROJECT_ID)["status"] == "NOT_APPLICABLE"
    with get_sqlite_connection() as conn:
        actions = {
            row[0]
            for row in conn.execute(
                "SELECT action_type FROM operation_logs WHERE project_id = ?",
                (PROJECT_ID,),
            ).fetchall()
        }
    assert {"SPECIAL_FUND_CONTEXT_LINKED", "SPECIAL_FUND_CONTEXT_REMOVED"} <= actions
    state = analysis_refresh_service.get_state(PROJECT_ID)
    assert state["status"] == "stale"
    assert state["data_version"] == 3
    assert state["last_reason"] == f"专项资金背景删除：{created['id']}"


def test_special_fund_context_migrations_are_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_sqlite_migrations()
    with get_sqlite_connection() as conn:
        table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'special_fund_context_extensions'"
        ).fetchone()
    assert table is not None
    with get_sqlite_connection() as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(special_fund_context_extensions)").fetchall()}
    assert {
        "fund_policy_id", "fund_policy_version", "beneficiary_qualification", "application_id",
        "fund_project_id", "acceptance_event_id", "contract_id", "invoice_ids_json",
        "calculated_data_completeness", "completeness_items_json",
    } <= columns


def test_special_fund_context_normalizes_scalar_ids_and_tolerates_dirty_completeness(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    created = special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "历史数据容错测试",
        "fund_type": "OTHER_SPECIAL_FUNDS",
        "reviewer_ids": "reviewer-1",
        "verification_status": "verified",
        "data_completeness": 0.8,
    })
    assert created["reviewer_ids"] == ["reviewer-1"]

    with get_sqlite_connection() as conn:
        conn.execute(
            "UPDATE special_fund_context_extensions SET reviewer_ids_json = ?, approver_ids_json = ?, data_completeness = ? WHERE id = ?",
            ('"reviewer-2"', '{"bad": true}', "invalid", created["id"]),
        )

    loaded = special_fund_context_service.get(PROJECT_ID, created["id"])
    assert loaded["reviewer_ids"] == ["reviewer-2"]
    assert loaded["approver_ids"] == []
    assert special_fund_context_service.status(PROJECT_ID)["status"] == "INSUFFICIENT_DATA"


def test_new_context_calculates_completeness_from_actual_evidence(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    created = special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "完整专项资金背景",
        "fund_program_id": "program-1",
        "fund_type": "PROJECT_CONSTRUCTION_FUNDS",
        "fund_policy_id": "测试财建〔2025〕8号",
        "fund_policy_version": "2025版",
        "source_document_ids": ["doc-1"],
        "fund_source": "测试县财政局",
        "fund_purpose": "农村公路建设",
        "restricted_use": "不得用于日常支出",
        "allocation_batch_id": "batch-1",
        "paid_amount": 500000,
        "payment_date": "2025-03-01",
        "disbursement_account_id": "account-out",
        "receiving_account_id": "account-in",
        "beneficiary_person_id": "beneficiary-1",
        "beneficiary_qualification": "符合项目受益条件，资格材料编号Q-1",
        "reviewer_ids": ["reviewer-1"],
        "contract_id": "contract-1",
        "invoice_ids": ["invoice-1", "invoice-2"],
        "acceptance_event_id": "acceptance-1",
        "data_completeness": 0.1,
        "calculate_completeness": True,
        "verification_status": "verified",
    })

    assert created["data_completeness"] == 1.0
    assert created["calculated_data_completeness"] == 1.0
    assert created["fund_policy_id"] == "测试财建〔2025〕8号"
    assert created["beneficiary_qualification"].startswith("符合")
    assert created["invoice_ids"] == ["invoice-1", "invoice-2"]
    assert len(created["completeness_items"]) == 8
    assert all(item["complete"] for item in created["completeness_items"])
    assert special_fund_context_service.status(PROJECT_ID)["status"] == "APPLICABLE"


def test_old_context_keeps_declared_completeness_for_compatibility(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    created = special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "旧客户端背景",
        "fund_type": "OTHER_SPECIAL_FUNDS",
        "data_completeness": 0.88,
        "verification_status": "verified",
    })
    assert created["data_completeness"] == 0.88
    assert created["calculated_data_completeness"] is None
    assert special_fund_context_service.status(PROJECT_ID)["status"] == "APPLICABLE"


def test_context_id_cannot_overwrite_another_project(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES ('project-2', '其他项目', 'OTHER')"
        )
    created = special_fund_context_service.save(PROJECT_ID, {
        "id": "shared-context-id",
        "fund_program_name": "原项目专项资金",
        "fund_type": "OTHER_SPECIAL_FUNDS",
    })

    with pytest.raises(ValueError, match="属于其他项目"):
        special_fund_context_service.save("project-2", {
            "id": created["id"],
            "fund_program_name": "试图覆盖",
            "fund_type": "RELIEF_FUNDS",
        })

    assert special_fund_context_service.get(PROJECT_ID, created["id"])["fund_program_name"] == "原项目专项资金"
    assert analysis_refresh_service.get_state("project-2")["data_version"] == 0


def test_context_rejects_known_cross_project_entities_but_allows_external_references(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES ('project-2', '其他项目', 'OTHER')"
        )
        conn.execute(
            "INSERT INTO project_people (id, project_id, person_name) VALUES ('foreign-person', 'project-2', '外项目人员')"
        )

    with pytest.raises(ValueError, match="受益人员不属于当前项目"):
        special_fund_context_service.save(PROJECT_ID, {
            "fund_program_name": "跨项目引用测试",
            "fund_type": "RELIEF_FUNDS",
            "beneficiary_person_id": "foreign-person",
        })

    created = special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "外部材料编号兼容测试",
        "fund_type": "RELIEF_FUNDS",
        "beneficiary_person_id": "external-person-reference",
        "source_document_ids": ["external-document-reference"],
    })
    assert created["beneficiary_person_id"] == "external-person-reference"
    assert created["source_document_ids"] == ["external-document-reference"]
