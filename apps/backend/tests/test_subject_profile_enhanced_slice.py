from app.core.config import settings
from app.db.duckdb import get_duckdb_connection, run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.models.analysis import AnalysisMode
from app.models.enhanced_analysis import AUTHORITY_TAGS, RESOURCE_TAGS, SubjectType, subject_profile_option_catalog
from app.services.analysis_orchestrator import analysis_orchestrator
from app.services.clue_merge_service import clue_merge_service
from app.services.profile_enhancement_service import profile_enhancement_service
from app.services.profile_scenario_registry import GOVERNMENT_SCENARIO
from app.services.flow_service import flow_service
from app.services.legacy_special_fund_adapter import legacy_special_fund_adapter
from app.services.settings_service import settings_service
from app.services.special_fund_context_service import special_fund_context_service
from app.services.subject_profile_service import subject_profile_service
from app.services.report_service import report_service
from openpyxl import load_workbook
from docx import Document
from datetime import date
import json
import pytest


PROJECT_ID = "enhanced-slice-project"
LEADER_ID = "leader-1"
SPOUSE_ID = "spouse-1"
CONTRACTOR_ACCOUNT = "6222000000001001"
SPOUSE_ACCOUNT = "6222000000001002"
CONTROLLED_COMPANY_ID = "controlled-company-1"
CONTROLLED_COMPANY_ACCOUNT = "6222000000001003"


def test_subject_profile_deserialization_normalizes_dirty_historical_json_fields():
    profile = subject_profile_service._deserialize_profile({
        "legal_status_tags_json": '"PUBLIC_OFFICIAL"',
        "related_person_ids_json": '"person-2"',
        "controlled_account_ids_json": '{"bad": true}',
        "controlled_company_ids_json": "null",
        "information_source_ids_json": "not-json",
        "is_active": 1,
    })
    event = subject_profile_service._deserialize_event({
        "counterparty_ids_json": '"company-1"',
        "related_transaction_ids_json": "12",
        "source_document_ids_json": '{"bad": true}',
        "normal_explanations_json": '"\u5b58\u5728\u6b63\u5e38\u5c65\u7ea6\u53ef\u80fd"',
    })

    assert profile["legal_status_tags"] == ["PUBLIC_OFFICIAL"]
    assert profile["related_person_ids"] == ["person-2"]
    assert profile["controlled_account_ids"] == []
    assert profile["controlled_company_ids"] == []
    assert profile["information_source_ids"] == []
    assert profile["is_active"] is True
    assert event["counterparty_ids"] == ["company-1"]
    assert event["related_transaction_ids"] == ["12"]
    assert event["source_document_ids"] == []
    assert event["normal_explanations"] == ["存在正常履约可能"]


def _setup_case(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            """
            INSERT INTO projects (
                id, project_name, project_code, investigation_start_date, investigation_end_date
            ) VALUES (?, '主体增强切片测试', 'ENHANCED-SLICE', '2025-01-01', '2025-12-31')
            """,
            (PROJECT_ID,),
        )
        conn.execute(
            "INSERT INTO project_people (id, project_id, person_name, verification_status) VALUES (?, ?, '测试领导', 'verified')",
            (LEADER_ID, PROJECT_ID),
        )
        conn.execute(
            "INSERT INTO project_people (id, project_id, person_name, verification_status) VALUES (?, ?, '测试配偶', 'verified')",
            (SPOUSE_ID, PROJECT_ID),
        )
        conn.execute(
            """
            INSERT INTO entity_relations (
                id, project_id, subject_type, subject_id, subject_text, relation_type,
                target_type, target_id, target_text, confidence, verification_status, source_text
            ) VALUES ('relation-spouse', ?, 'person', ?, '测试领导', '配偶',
                      'person', ?, '测试配偶', 1.0, 'verified', '户籍及婚姻资料')
            """,
            (PROJECT_ID, LEADER_ID, SPOUSE_ID),
        )
        conn.execute(
            """
            INSERT INTO project_accounts (
                id, project_id, account_name, account_number, owner_entity_type,
                owner_entity_id, verification_status
            ) VALUES ('account-spouse', ?, '测试配偶', ?, 'person', ?, 'verified')
            """,
            (PROJECT_ID, SPOUSE_ACCOUNT, SPOUSE_ID),
        )
        conn.execute(
            """
            INSERT INTO project_accounts (
                id, project_id, account_name, account_number, verification_status
            ) VALUES ('account-contractor', ?, '测试工程公司', ?, 'verified')
            """,
            (PROJECT_ID, CONTRACTOR_ACCOUNT),
        )
    transactions = [
        ("fund-in", CONTRACTOR_ACCOUNT, "测试工程公司", "2025-03-01", "09:00:00", 100000, 0, "测试县财政局", "9900000000001001", "工程建设专项资金", 1),
        ("contractor-to-spouse", CONTRACTOR_ACCOUNT, "测试工程公司", "2025-03-03", "10:00:00", 0, 80000, "测试配偶", SPOUSE_ACCOUNT, "往来款", 2),
        ("spouse-from-contractor", SPOUSE_ACCOUNT, "测试配偶", "2025-03-03", "10:00:00", 80000, 0, "测试工程公司", CONTRACTOR_ACCOUNT, "往来款", 3),
    ]
    with get_duckdb_connection() as conn:
        for tx_id, account, name, tx_date, tx_time, income, expense, cp_name, cp_account, summary, row in transactions:
            conn.execute(
                """
                INSERT INTO transactions (
                    transaction_id, project_id, source_file_id, source_row,
                    account_name, account_number, transaction_date, transaction_time,
                    income_amount, expense_amount, counterparty_name, counterparty_account,
                    transaction_summary, extraction_confidence, verification_status
                ) VALUES (?, ?, 'enhanced-source', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.99, 'auto_pass')
                """,
                [tx_id, PROJECT_ID, row, name, account, tx_date, tx_time, income, expense, cp_name, cp_account, summary],
            )


def _save_profile(
    role_start: str = "2024-01-01",
    role_end: str = "2026-12-31",
    *,
    subject_type: str = "GOVERNMENT_LEADER",
    authority_tags: list[str] | None = None,
    resource_tags: list[str] | None = None,
    controlled_company_ids: list[str] | None = None,
    controlled_account_ids: list[str] | None = None,
    related_person_ids: list[str] | None = None,
    legal_status_tags: list[str] | None = None,
    public_duty_status: str = "confirmed",
    organization_id: str | None = None,
    organization_ownership_type: str | None = None,
) -> dict:
    authority_tags = authority_tags or ["PROJECT_APPROVAL", "PROJECT_PAYMENT_APPROVAL"]
    resource_tags = resource_tags or ["PROJECT_FUNDS"]
    return subject_profile_service.save_profile(PROJECT_ID, LEADER_ID, {
        "subject_type": subject_type,
        "organization_id": organization_id,
        "organization_ownership_type": organization_ownership_type,
        "legal_status_tags": legal_status_tags or [],
        "position_name": "分管工程项目副县长",
        "role_start_date": role_start,
        "role_end_date": role_end,
        "public_duty_status": public_duty_status,
        "public_duty_confidence": 1.0,
        "related_person_ids": [SPOUSE_ID] if related_person_ids is None else related_person_ids,
        "controlled_account_ids": controlled_account_ids or [],
        "controlled_company_ids": controlled_company_ids or [],
        "verification_status": "verified",
        "authorities": [
            {
                "authority_tag": authority_tag,
                "valid_from": role_start,
                "valid_to": role_end,
                "confidence": 1.0,
                "verification_status": "verified",
                "source_text": "分工文件载明分管工程项目审批",
            }
            for authority_tag in authority_tags
        ],
        "resources": [
            {
                "resource_tag": resource_tag,
                "valid_from": role_start,
                "valid_to": role_end,
                "confidence": 0.95,
                "verification_status": "verified",
            }
            for resource_tag in resource_tags
        ],
        "duty_events": [
            {
                "event_type": authority_tags[0],
                "event_name": "测试工程项目付款审批",
                "event_date": "2025-02-28",
                "project_name": "测试工程项目",
                "contract_id": "contract-1",
                "acceptance_reference": "acceptance-1",
                "source_document_ids": ["document-1"],
                "information_nature": "objective_record",
                "source_text": "项目付款审批表载明由测试领导审核",
                "normal_explanations": ["承包商与收款人主张存在真实借款，尚需核对借据及资金用途"],
                "verification_status": "verified",
                "confidence": 0.95,
            }
        ],
    })


def test_subject_profile_persists_only_an_organization_from_the_current_project(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    with get_sqlite_connection() as conn:
        conn.execute(
            """INSERT INTO project_companies (
                   id, project_id, company_name, organization_type, verification_status
               ) VALUES ('employer-1', ?, '测试任职单位', 'institution', 'verified')""",
            (PROJECT_ID,),
        )

    profile = subject_profile_service.save_profile(PROJECT_ID, LEADER_ID, {
        "subject_type": "PUBLIC_INSTITUTION_MANAGER",
        "organization_id": "employer-1",
        "organization_type": "company",
        "organization_ownership_type": "public_institution",
        "position_name": "项目负责人",
        "role_start_date": "2024-01-01",
        "role_end_date": "2026-12-31",
        "public_duty_status": "confirmed",
        "verification_status": "verified",
        "authorities": [{
            "authority_tag": "PROCUREMENT",
            "valid_from": "2024-01-01",
            "valid_to": "2026-12-31",
            "verification_status": "verified",
        }],
        "resources": [],
        "duty_events": [{
            "event_type": "PROCUREMENT",
            "event_name": "测试采购事项",
            "event_date": "2025-04-01",
            "organization_id": "employer-1",
            "counterparty_ids": [SPOUSE_ID],
            "verification_status": "verified",
        }],
    })

    assert profile["organization_id"] == "employer-1"
    assert profile["organization_type"] == "institution"
    assert profile["organization_ownership_type"] == "public_institution"
    assert profile["duty_events"][0]["organization_id"] == "employer-1"
    assert profile["duty_events"][0]["counterparty_ids"] == [SPOUSE_ID]

    with pytest.raises(ValueError, match="任职单位不属于当前项目"):
        subject_profile_service.save_profile(PROJECT_ID, LEADER_ID, {
            "subject_type": "PUBLIC_INSTITUTION_MANAGER",
            "organization_id": "missing-employer",
            "position_name": "项目负责人",
            "role_start_date": "2024-01-01",
            "authorities": [{
                "authority_tag": "PROCUREMENT",
                "valid_from": "2024-01-01",
                "verification_status": "verified",
            }],
        })


def test_duty_event_entities_must_belong_to_the_current_project(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    base_payload = {
        "subject_type": "GOVERNMENT_LEADER",
        "position_name": "项目负责人",
        "role_start_date": "2024-01-01",
        "role_end_date": "2026-12-31",
        "authorities": [{
            "authority_tag": "PROJECT_PAYMENT_APPROVAL",
            "valid_from": "2024-01-01",
            "valid_to": "2026-12-31",
            "verification_status": "verified",
        }],
    }
    with pytest.raises(ValueError, match="涉及单位不属于当前项目"):
        subject_profile_service.save_profile(PROJECT_ID, LEADER_ID, {
            **base_payload,
            "duty_events": [{
                "event_type": "PROJECT_PAYMENT_APPROVAL",
                "event_name": "错误单位事项",
                "event_date": "2025-04-01",
                "organization_id": "another-project-company",
            }],
        })
    with pytest.raises(ValueError, match="不属于当前项目的涉及对象"):
        subject_profile_service.save_profile(PROJECT_ID, LEADER_ID, {
            **base_payload,
            "duty_events": [{
                "event_type": "PROJECT_PAYMENT_APPROVAL",
                "event_name": "错误对象事项",
                "event_date": "2025-04-01",
                "counterparty_ids": ["another-project-person"],
            }],
        })


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("related_person_ids", ["another-project-person"], "重点关系人"),
        ("controlled_account_ids", ["another-project-account"], "明确控制账户"),
        ("controlled_company_ids", ["another-project-company"], "明确控制单位"),
        ("related_person_ids", [LEADER_ID], "不能同时作为自己的重点关系人"),
    ],
)
def test_subject_profile_scope_entities_must_belong_to_current_project(
    tmp_path, monkeypatch, field, value, message,
):
    _setup_case(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match=message):
        subject_profile_service.save_profile(PROJECT_ID, LEADER_ID, {
            "subject_type": "GOVERNMENT_LEADER",
            "position_name": "项目负责人",
            "role_start_date": "2024-01-01",
            "role_end_date": "2026-12-31",
            "authorities": [{
                "authority_tag": "PROJECT_PAYMENT_APPROVAL",
                "valid_from": "2024-01-01",
                "valid_to": "2026-12-31",
                "verification_status": "verified",
            }],
            field: value,
        })


@pytest.mark.parametrize(
    ("subject_type", "authority_tag", "resource_tag", "scenario_id", "expected_text"),
    [
        (
            "STATE_OWNED_ENTERPRISE_MANAGER", "SUPPLIER_SELECTION", "STATE_OWNED_FUNDS",
            "SOE_FUNDS_TO_RELATED_ACCOUNT", "国企采购、供应商选择、合同、项目付款或国有资产管理",
        ),
        (
            "PUBLIC_INSTITUTION_MANAGER", "PROCUREMENT", "FISCAL_SPECIAL_FUNDS",
            "PUBLIC_INSTITUTION_FUNDS_TO_RELATED_ACCOUNT", "事业单位项目、采购、合同、付款、报销、专项资金或国有资产管理",
        ),
        (
            "VILLAGE_SECRETARY", "COMPENSATION_REVIEW", "COLLECTIVE_FUNDS",
            "VILLAGE_PUBLIC_COLLECTIVE_FUND_TO_RELATED_ACCOUNT", "补偿、补助、救助、村级工程或集体资金管理",
        ),
    ],
)
def test_phase6_subject_packs_reuse_the_same_evidence_chain(
    tmp_path, monkeypatch, subject_type, authority_tag, resource_tag, scenario_id, expected_text,
):
    _setup_case(tmp_path, monkeypatch)
    _save_profile(
        subject_type=subject_type,
        authority_tags=[authority_tag],
        resource_tags=[resource_tag],
    )
    _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
        enhancement_options={"graph_depth": 4, "trace_window_days": 30},
    )

    preview = analysis_orchestrator.preview(context)
    assert preview["main_subject_profile_complete"] is True
    assert preview["enhanced_scenarios_count"] == 1
    assessment = preview["scenario_assessments"][0]
    assert assessment["status"] == "APPLICABLE"
    assert assessment["scenario_id"] == scenario_id
    assert authority_tag in assessment["matched_authority_tags"]
    assert resource_tag in assessment["matched_resource_tags"]

    result = analysis_orchestrator.run(context)
    assert result["enhanced_scenarios"] == [scenario_id]
    assert result["enhanced_clues_count"] == 1
    clue = clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])[0]
    assert clue["scenario_id"] == scenario_id
    assert expected_text in clue["enhancement_reasons"][0]
    assert any(item.get("context_type") == "RESOURCE" for item in clue["authority_context"])
    assert any(expected_text in item["description"] for item in clue["supporting_facts"])


def test_phase6_controlled_company_account_is_included_in_soe_scan(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    with get_sqlite_connection() as conn:
        conn.execute(
            """
            INSERT INTO project_companies (
                id, project_id, company_name, actual_controller, verification_status
            ) VALUES (?, ?, '主要对象控制公司', '测试领导', 'verified')
            """,
            (CONTROLLED_COMPANY_ID, PROJECT_ID),
        )
        conn.execute(
            """
            INSERT INTO project_accounts (
                id, project_id, account_name, account_number, owner_entity_type,
                owner_entity_id, verification_status
            ) VALUES ('controlled-company-account', ?, '主要对象控制公司', ?, 'company', ?, 'verified')
            """,
            (PROJECT_ID, CONTROLLED_COMPANY_ACCOUNT, CONTROLLED_COMPANY_ID),
        )
    with get_duckdb_connection() as conn:
        conn.execute(
            """
            UPDATE transactions
            SET counterparty_name = '主要对象控制公司', counterparty_account = ?
            WHERE project_id = ? AND transaction_id = 'contractor-to-spouse'
            """,
            [CONTROLLED_COMPANY_ACCOUNT, PROJECT_ID],
        )
    _save_profile(
        subject_type="STATE_OWNED_ENTERPRISE_MANAGER",
        authority_tags=["SUPPLIER_SELECTION"],
        resource_tags=["STATE_OWNED_FUNDS"],
        controlled_company_ids=[CONTROLLED_COMPANY_ID],
    )
    _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
        enhancement_options={"graph_depth": 4, "trace_window_days": 30},
    )

    result = analysis_orchestrator.run(context)
    clue = clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])[0]
    assert clue["scenario_id"] == "SOE_FUNDS_TO_RELATED_ACCOUNT"
    assert clue["related_entities"][0]["person_id"] == CONTROLLED_COMPANY_ID
    assert clue["related_entities"][0]["person_name"] == "主要对象控制公司"
    assert clue["related_entities"][0]["relationship"] == "本人或控制账户"


def test_company_control_relation_is_not_misclassified_as_related_person(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO project_companies (id, project_id, company_name, verification_status) VALUES (?, ?, '关系确认的控制公司', 'verified')",
            (CONTROLLED_COMPANY_ID, PROJECT_ID),
        )
        conn.execute(
            """
            INSERT INTO entity_relations (
                id, project_id, subject_type, subject_id, subject_text, relation_type,
                target_type, target_id, target_text, confidence, verification_status, source_text,
                valid_from, valid_to
            ) VALUES ('relation-company-control', ?, 'person', ?, '测试领导', '实际控制',
                      'company', ?, '关系确认的控制公司', 1.0, 'verified', '工商资料和实际经营材料',
                      '2025-01-01', '2025-12-31')
            """,
            (PROJECT_ID, LEADER_ID, CONTROLLED_COMPANY_ID),
        )
        conn.execute(
            """
            INSERT INTO project_accounts (
                id, project_id, account_name, account_number, owner_entity_type,
                owner_entity_id, verification_status
            ) VALUES ('relation-company-account', ?, '关系确认的控制公司', ?, 'company', ?, 'verified')
            """,
            (PROJECT_ID, CONTROLLED_COMPANY_ACCOUNT, CONTROLLED_COMPANY_ID),
        )
        conn.execute(
            """INSERT INTO account_ownership_evidence (
                   id, project_id, account_id, owner_entity_type, owner_entity_id,
                   link_type, confidence, verification_status, valid_from, valid_to, evidence_json
               ) VALUES ('relation-company-account-evidence', ?, 'relation-company-account',
                         'company', ?, 'manual_verification', 1.0, 'verified',
                         '2025-01-01', '2025-12-31', '{"source_text":"银行开户资料第2页"}')""",
            (PROJECT_ID, CONTROLLED_COMPANY_ID),
        )
    with get_duckdb_connection() as conn:
        conn.execute(
            "UPDATE transactions SET counterparty_name = '关系确认的控制公司', counterparty_account = ? WHERE transaction_id = 'contractor-to-spouse'",
            [CONTROLLED_COMPANY_ACCOUNT],
        )
    _save_profile(subject_type="STATE_OWNED_ENTERPRISE_MANAGER", authority_tags=["SUPPLIER_SELECTION"], resource_tags=["STATE_OWNED_FUNDS"])
    profile = subject_profile_service.resolve(PROJECT_ID, LEADER_ID)

    assert profile is not None
    assert profile["related_person_ids"] == [SPOUSE_ID]
    assert profile["resolved_controlled_company_ids"] == [CONTROLLED_COMPANY_ID]
    company_relation = next(item for item in profile["relationships"] if item["id"] == "relation-company-control")
    assert company_relation["related_entity_type"] == "company"
    assert company_relation["related_person_id"] is None

    _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )
    result = analysis_orchestrator.run(context)
    clue = clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])[0]

    assert clue["related_entities"][0]["person_name"] == "关系确认的控制公司"
    assert clue["related_entities"][0]["relationship"] == "实际控制"
    assert clue["relationship_score"] == 100.0
    ownership_fact = next(item for item in clue["supporting_facts"] if item["fact_type"] == "ACCOUNT_OWNERSHIP")
    relationship_fact = next(item for item in clue["supporting_facts"] if item["fact_type"] == "SUBJECT_RELATIONSHIP")
    assert ownership_fact["ownership_evidence"][0]["source_text"] == "银行开户资料第2页"
    assert ownership_fact["ownership_evidence"][0]["valid_from"] == "2025-01-01"
    assert relationship_fact["source_text"] == "工商资料和实际经营材料"
    assert "银行开户资料第2页" in report_service._fact_text(ownership_fact)


def test_expired_relation_is_not_used_for_current_investigation_period(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    with get_sqlite_connection() as conn:
        conn.execute(
            "UPDATE entity_relations SET valid_from = '2020-01-01', valid_to = '2020-12-31' WHERE id = 'relation-spouse'"
        )
    _save_profile(related_person_ids=[])
    profile = subject_profile_service.resolve(PROJECT_ID, LEADER_ID)

    assert profile is not None
    assert profile["related_person_ids"] == []
    assert all(item["id"] != "relation-spouse" for item in profile["relationships"])
    assert all(item["id"] != "account-spouse" for item in profile["controlled_accounts"])

    _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )
    result = analysis_orchestrator.run(context)

    assert result["enhanced_clues_count"] == 0


def test_expired_account_ownership_evidence_stops_implicit_account_expansion(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    with get_sqlite_connection() as conn:
        conn.execute(
            "UPDATE entity_relations SET valid_from = '2025-01-01', valid_to = '2025-12-31' WHERE id = 'relation-spouse'"
        )
        conn.execute(
            """INSERT INTO account_ownership_evidence (
                   id, project_id, account_id, owner_entity_type, owner_entity_id,
                   link_type, confidence, verification_status, valid_from, valid_to
               ) VALUES ('expired-spouse-ownership', ?, 'account-spouse', 'person', ?,
                         'manual_verification', 1.0, 'verified', '2020-01-01', '2020-12-31')""",
            (PROJECT_ID, SPOUSE_ID),
        )
    _save_profile()
    profile = subject_profile_service.resolve(PROJECT_ID, LEADER_ID)

    assert profile is not None
    account = next(item for item in profile["controlled_accounts"] if item["id"] == "account-spouse")
    assert account["ownership_time_status"] == "expired"

    _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )
    result = analysis_orchestrator.run(context)

    assert result["enhanced_clues_count"] == 0


def test_phase6_mismatched_authority_is_blocked_in_preview(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile(
        subject_type="VILLAGE_SECRETARY",
        authority_tags=["PERSONNEL_APPOINTMENT"],
        resource_tags=["COLLECTIVE_FUNDS"],
    )
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    preview = analysis_orchestrator.preview(context)
    assert preview["main_subject_profile_complete"] is False
    assert preview["enhanced_scenarios_count"] == 0
    assert "缺少与当前主体身份相匹配的有效职权" in preview["missing_profile_fields"]
    assessment = preview["scenario_assessments"][0]
    assert assessment["status"] == "INSUFFICIENT_DATA"
    assert "缺少与当前主体身份相匹配的有效职权" in assessment["missing_requirements"]
    with pytest.raises(ValueError, match="主体画像不完整"):
        analysis_orchestrator.run(context)


def test_enhanced_preview_marks_scenario_not_applicable_when_project_has_no_fund_context(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile()
    _enable_slice()
    with get_duckdb_connection() as conn:
        conn.execute("DELETE FROM transactions WHERE project_id = ?", [PROJECT_ID])
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    preview = analysis_orchestrator.preview(context)

    assert preview["main_subject_profile_complete"] is True
    assert preview["enhanced_scenarios_count"] == 0
    assessment = preview["scenario_assessments"][0]
    assert assessment["status"] == "NOT_APPLICABLE"
    assert assessment["fund_context_status"] == "NOT_APPLICABLE"
    assert "没有可供追踪的专项或集体资金" in assessment["missing_requirements"][0]


@pytest.mark.parametrize(
    ("legal_status_tag", "authority_tag", "resource_tag", "scenario_id", "missing_text"),
    [
        (
            "ASSIST_GOV_ADMINISTRATION", "COMPENSATION_REVIEW", "LAND_COMPENSATION_FUNDS",
            "VILLAGE_GOVERNMENT_ASSIST_FUND_TO_RELATED_ACCOUNT", None,
        ),
        (
            "MANAGE_VILLAGE_COLLECTIVE_AFFAIRS", "PROJECT_PAYMENT_APPROVAL", "COLLECTIVE_FUNDS",
            "VILLAGE_COLLECTIVE_FUND_TO_RELATED_ACCOUNT", None,
        ),
        (
            "MIXED_OR_UNKNOWN", "COMPENSATION_REVIEW", "COLLECTIVE_FUNDS",
            "VILLAGE_PUBLIC_COLLECTIVE_FUND_TO_RELATED_ACCOUNT", "需要区分该事项属于协助政府管理还是村集体事务",
        ),
    ],
)
def test_phase6_village_duty_tracks_are_kept_separate(
    tmp_path, monkeypatch, legal_status_tag, authority_tag, resource_tag, scenario_id, missing_text,
):
    _setup_case(tmp_path, monkeypatch)
    _save_profile(
        subject_type="VILLAGE_SECRETARY",
        authority_tags=[authority_tag],
        resource_tags=[resource_tag],
        legal_status_tags=[legal_status_tag],
    )
    _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    result = analysis_orchestrator.run(context)
    clue = clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])[0]
    assert clue["scenario_id"] == scenario_id
    if missing_text:
        assert missing_text in clue["missing_elements"]
    else:
        assert "需要区分该事项属于协助政府管理还是村集体事务" not in clue["missing_elements"]


def test_phase6_soe_uncertain_public_duty_runs_as_candidate_and_marks_missing_evidence(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile(
        subject_type="STATE_OWNED_ENTERPRISE_STAFF",
        authority_tags=["PROCUREMENT"],
        resource_tags=["STATE_OWNED_FUNDS"],
        public_duty_status="pending",
    )
    _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    result = analysis_orchestrator.run(context)
    clue = clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])[0]
    assert clue["scenario_id"] == "SOE_FUNDS_TO_RELATED_ACCOUNT"
    assert clue["legal_applicability_confidence"] == 50.0
    assert "国企人员在相关事项中是否履行公共管理职责尚未核实" in clue["missing_elements"]


def test_public_institution_uncertain_duty_keeps_candidate_but_requests_scope_evidence(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile(
        subject_type="PUBLIC_INSTITUTION_MANAGER",
        authority_tags=["SPECIAL_FUND_APPROVAL"],
        resource_tags=["FISCAL_SPECIAL_FUNDS"],
        public_duty_status="pending",
    )
    _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    preview = analysis_orchestrator.preview(context)
    assert preview["scenario_assessments"][0]["scenario_id"] == "PUBLIC_INSTITUTION_FUNDS_TO_RELATED_ACCOUNT"
    assert preview["scenario_assessments"][0]["status"] == "APPLICABLE"
    result = analysis_orchestrator.run(context)
    clue = clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])[0]
    assert clue["scenario_id"] == "PUBLIC_INSTITUTION_FUNDS_TO_RELATED_ACCOUNT"
    assert clue["legal_applicability_confidence"] < 75.0
    assert "事业单位管理人员在相关事项中的管理职责和权限范围尚未核实" in clue["missing_elements"]


def test_preview_rejects_fund_type_that_does_not_match_subject_scenario(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile(
        subject_type="PUBLIC_INSTITUTION_MANAGER",
        authority_tags=["SPECIAL_FUND_APPROVAL"],
        resource_tags=["FISCAL_SPECIAL_FUNDS"],
    )
    _save_special_fund_context("LAND_COMPENSATION")
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    preview = analysis_orchestrator.preview(context)
    assessment = preview["scenario_assessments"][0]

    assert preview["enhanced_scenarios_count"] == 0
    assert assessment["status"] == "NOT_APPLICABLE"
    assert assessment["matched_fund_types"] == []
    assert assessment["incompatible_fund_types"] == ["LAND_COMPENSATION"]
    assert "当前已登记资金类型不适用于所选主体增强场景" in assessment["missing_requirements"]


def test_runtime_does_not_enhance_mismatched_structured_fund_context(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile(
        subject_type="PUBLIC_INSTITUTION_MANAGER",
        authority_tags=["SPECIAL_FUND_APPROVAL"],
        resource_tags=["FISCAL_SPECIAL_FUNDS"],
    )
    _save_special_fund_context("LAND_COMPENSATION")
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    result = analysis_orchestrator.run(context)

    assert result["special_fund_anomalies_count"] >= 1
    assert result["enhanced_clues_count"] == 0
    assert result["enhanced_scenarios"] == []
    assert result["enhanced_scan_reason"] == "已关联的专项资金类型不适用于当前主体增强场景"


def _enable_slice() -> None:
    settings_service.update({
        "enable_subject_profile_enhanced_scan": True,
        "enable_legacy_special_fund_adapter": True,
        "enable_special_fund_auto_activation": True,
        "enable_unified_clue_merge": True,
    })


def _save_special_fund_context(fund_type: str = "PROJECT_CONSTRUCTION_FUNDS") -> dict:
    return special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "测试工程建设专项资金",
        "fund_type": fund_type,
        "fund_source": "测试县财政局",
        "fund_purpose": "测试工程建设",
        "restricted_use": "仅限合同约定工程支出",
        "allocation_batch_id": "batch-1",
        "allocation_amount": 100000,
        "paid_amount": 100000,
        "payment_date": "2025-03-01",
        "project_name": "测试工程项目",
        "fund_policy_id": "policy-1",
        "fund_policy_version": "2025版",
        "beneficiary_person_id": SPOUSE_ID,
        "beneficiary_qualification": "经审核符合项目资金拨付条件",
        "contract_id": "contract-1",
        "acceptance_event_id": "acceptance-1",
        "reviewer_ids": [LEADER_ID],
        "approver_ids": [LEADER_ID],
        "source_document_ids": ["fund-document-1"],
        "data_completeness": 0.9,
        "verification_status": "verified",
    })


def test_non_state_enterprise_manager_requires_employer_and_uses_restricted_fund_scenario(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile(
        subject_type="NON_STATE_ENTERPRISE_MANAGER",
        authority_tags=["PROJECT_PAYMENT_APPROVAL"],
        resource_tags=["UNIT_FUNDS", "PROJECT_FUNDS"],
        public_duty_status="not_applicable",
    )
    incomplete = subject_profile_service.resolve(PROJECT_ID, LEADER_ID)
    assert "缺少任职单位" in incomplete["missing_fields"]

    with get_sqlite_connection() as conn:
        conn.execute(
            """INSERT INTO project_companies (
                   id, project_id, company_name, organization_type, verification_status
               ) VALUES ('private-employer', ?, '测试民营工程公司', 'company', 'verified')""",
            (PROJECT_ID,),
        )
        conn.execute(
            """INSERT INTO project_accounts (
                   id, project_id, account_name, account_number, owner_entity_type,
                   owner_entity_id, verification_status
               ) VALUES ('private-employer-account', ?, '测试民营工程公司',
                         '6222000000001999', 'company', 'private-employer', 'verified')""",
            (PROJECT_ID,),
        )
    _save_profile(
        subject_type="NON_STATE_ENTERPRISE_MANAGER",
        authority_tags=["PROJECT_PAYMENT_APPROVAL"],
        resource_tags=["UNIT_FUNDS", "PROJECT_FUNDS"],
        public_duty_status="not_applicable",
        organization_id="private-employer",
        organization_ownership_type="non_state_owned",
    )
    _save_special_fund_context("PROJECT_CONSTRUCTION_FUNDS")
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    preview = analysis_orchestrator.preview(context)
    assert preview["main_subject_profile_complete"] is True
    assert preview["employment_organization_account_count"] == 1
    assert preview["verified_employment_organization_account_count"] == 1
    assert preview["scenario_assessments"][0]["scenario_id"] == (
        "NON_STATE_ENTERPRISE_RESTRICTED_FUNDS_TO_RELATED_ACCOUNT"
    )
    assert preview["scenario_assessments"][0]["status"] == "APPLICABLE"

    result = analysis_orchestrator.run(context)
    assert result["enhanced_scenarios"] == [
        "NON_STATE_ENTERPRISE_RESTRICTED_FUNDS_TO_RELATED_ACCOUNT"
    ]
    assert result["enhanced_clues_count"] == 1


def test_verified_employer_direct_transfer_detector_excludes_small_and_normal_payments(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    employer_account = "6222000000001999"
    employer_internal_account = "6222000000002999"
    with get_sqlite_connection() as conn:
        conn.execute(
            """INSERT INTO project_companies (
                   id, project_id, company_name, organization_type, verification_status
               ) VALUES ('private-employer', ?, '测试民营工程公司', 'company', 'verified')""",
            (PROJECT_ID,),
        )
        conn.execute(
            """INSERT INTO project_accounts (
                   id, project_id, account_name, account_number, owner_entity_type,
                   owner_entity_id, verification_status
               ) VALUES ('private-employer-account', ?, '测试民营工程公司', ?,
                         'company', 'private-employer', 'verified')""",
            (PROJECT_ID, employer_account),
        )
        conn.execute(
            """INSERT INTO project_accounts (
                   id, project_id, account_name, account_number, owner_entity_type,
                   owner_entity_id, verification_status
               ) VALUES ('private-employer-internal-account', ?, '测试民营工程公司', ?,
                         'company', 'private-employer', 'verified')""",
            (PROJECT_ID, employer_internal_account),
        )
        conn.execute(
            """INSERT INTO project_accounts (
                   id, project_id, account_name, account_number, owner_entity_type,
                   owner_entity_id, verification_status
               ) VALUES ('dirty-duplicate-internal-account', ?, '测试配偶', ?,
                         'person', ?, 'verified')""",
            (PROJECT_ID, "6222 0000 0000 2999", SPOUSE_ID),
        )
    _save_profile(
        subject_type="NON_STATE_ENTERPRISE_MANAGER",
        authority_tags=["PROJECT_PAYMENT_APPROVAL"],
        resource_tags=["UNIT_FUNDS", "PROJECT_FUNDS"],
        public_duty_status="not_applicable",
        organization_id="private-employer",
        organization_ownership_type="non_state_owned",
        controlled_account_ids=["dirty-duplicate-internal-account"],
    )
    with get_sqlite_connection() as conn:
        conn.execute(
            """UPDATE case_duty_events
               SET event_date = '2025-05-25', event_end_date = '2025-06-05',
                   organization_id = 'private-employer', counterparty_ids_json = ?,
                   normal_explanations_json = '[]'
               WHERE project_id = ? AND main_subject_id = ?""",
            (json.dumps([SPOUSE_ID]), PROJECT_ID, LEADER_ID),
        )
        conn.execute(
            """INSERT INTO case_duty_events (
                   id, project_id, main_subject_id, profile_id, event_type, event_name,
                   event_date, event_end_date, organization_id, counterparty_ids_json,
                   verification_status
               )
               SELECT 'stale-employer-event', project_id, main_subject_id, profile_id,
                      event_type, '超过调查时间的同单位事项', '2024-01-01', '2024-01-31',
                      'private-employer', ?, 'verified'
               FROM case_duty_events
               WHERE project_id = ? AND main_subject_id = ? LIMIT 1""",
            (json.dumps([SPOUSE_ID]), PROJECT_ID, LEADER_ID),
        )
    with get_duckdb_connection() as conn:
        for tx_id, amount, summary, row_number in (
            ("employer-related-transfer", 80000, "往来款", 20),
            ("employer-small-transfer", 10000, "往来款", 21),
            ("employer-salary-transfer", 90000, "工资代发", 22),
            ("employer-internal-transfer", 120000, "内部调拨", 23),
            ("employer-card-alias-transfer", 70000, "往来款", 24),
            ("employer-source-card-alias-transfer", 65000, "往来款", 25),
        ):
            counterparty_account = (
                employer_internal_account
                if tx_id == "employer-internal-transfer"
                else SPOUSE_ACCOUNT
            )
            counterparty_name = (
                "测试民营工程公司"
                if tx_id == "employer-internal-transfer"
                else "测试配偶"
            )
            if tx_id == "employer-card-alias-transfer":
                counterparty_account = "0200000000001002"
            counterparty_card_number = (
                SPOUSE_ACCOUNT if tx_id == "employer-card-alias-transfer" else None
            )
            source_account = employer_account
            source_card_number = None
            if tx_id == "employer-source-card-alias-transfer":
                source_account = "0200000000001999"
                source_card_number = employer_account
            conn.execute(
                """INSERT INTO transactions (
                       transaction_id, project_id, source_file_id, source_row,
                       account_name, account_number, card_number, transaction_date, transaction_time,
                       income_amount, expense_amount, counterparty_name, counterparty_account,
                       counterparty_card_number,
                       transaction_summary, extraction_confidence, verification_status
                   ) VALUES (?, ?, 'employer-source', ?, '测试民营工程公司', ?, ?,
                             '2025-06-01', '10:00:00', 0, ?, ?, ?, ?, ?, 0.99, 'auto_pass')""",
                [
                    tx_id, PROJECT_ID, row_number, source_account, source_card_number, amount,
                    counterparty_name, counterparty_account, counterparty_card_number, summary,
                ],
            )
    settings_service.update({
        "enable_organization_fund_fact_detector": True,
        "enable_unified_clue_merge": True,
    })
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    preview = analysis_orchestrator.preview(context)
    assert preview["feature_flags"]["enable_organization_fund_fact_detector"] is True
    assert preview["scenario_assessments"][0]["organization_fund_fact_ready"] is True
    assert preview["scenario_assessments"][0]["status"] == "APPLICABLE"

    result = analysis_orchestrator.run(context)
    clues = clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])
    assert result["special_fund_adapter_applied"] is False
    assert result["enhanced_clues_count"] == 3
    assert sorted(item["transactions"] for item in clues) == [
        ["employer-card-alias-transfer"],
        ["employer-related-transfer"],
        ["employer-source-card-alias-transfer"],
    ]
    clues_by_transaction = {item["transactions"][0]: item for item in clues}
    clue = clues_by_transaction["employer-related-transfer"]
    assert clue["source_engines"] == [
        "ORGANIZATION_FUND_FACT_ENGINE", "PROFILE_ENHANCED_ENGINE",
    ]
    assert clue["fund_nature_context"]["fact_source_kind"] == (
        "ORGANIZATION_FUND_DIRECT_TRANSFER"
    )
    assert clue["fund_nature_context"]["detector_thresholds"] == {
        "minimum_amount": "50000",
    }
    with get_sqlite_connection() as conn:
        snapshot = conn.execute(
            "SELECT config_versions_json FROM analysis_config_snapshots WHERE id = ?",
            (result["analysis_config_snapshot_id"],),
        ).fetchone()
    assert json.loads(snapshot[0])["organization_fund_fact_policy"] == {
        "minimum_amount": 50000,
    }
    assert clue["existing_base_score"] == 40.0
    assert clue["flow_anomaly_score"] == 55.0
    assert clue["fund_nature_confidence"] == 35.0
    assert clue["data_quality_score"] >= 90.0
    assert clue["counterevidence"] == []
    assert "真实合同项下的经营付款或者项目支出" in clue["normal_explanations"]
    assert clue["duty_event_context"][0]["event_period_relation"] == "within_period"
    assert len(clue["duty_event_context"]) == 1
    assert clue["duty_event_context"][0]["matched_scope"] == ["付款单位", "收款主体"]
    assert "资金发生在履职事项登记期间内" in clue["duty_event_context"][0]["correlation_reasons"]
    assert "履职事项登记单位与本笔付款单位一致" in clue["duty_event_context"][0]["correlation_reasons"]
    assert "履职事项登记对象包含本笔收款主体" in clue["duty_event_context"][0]["correlation_reasons"]


def test_employer_transfer_continues_to_later_related_account_within_selected_depth(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    employer_account = "6222000000001999"
    leader_account = "6222000000001888"
    with get_sqlite_connection() as conn:
        conn.execute(
            """INSERT INTO project_companies (
                   id, project_id, company_name, organization_type, verification_status
               ) VALUES ('private-employer', ?, '测试民营工程公司', 'company', 'verified')""",
            (PROJECT_ID,),
        )
        conn.execute(
            """INSERT INTO project_accounts (
                   id, project_id, account_name, account_number, owner_entity_type,
                   owner_entity_id, verification_status
               ) VALUES ('private-employer-account', ?, '测试民营工程公司', ?,
                         'company', 'private-employer', 'verified')""",
            (PROJECT_ID, employer_account),
        )
        conn.execute(
            """INSERT INTO project_accounts (
                   id, project_id, account_name, account_number, owner_entity_type,
                   owner_entity_id, verification_status
               ) VALUES ('account-leader', ?, '测试领导', ?, 'person', ?, 'verified')""",
            (PROJECT_ID, leader_account, LEADER_ID),
        )
    _save_profile(
        subject_type="NON_STATE_ENTERPRISE_MANAGER",
        authority_tags=["PROJECT_PAYMENT_APPROVAL"],
        resource_tags=["UNIT_FUNDS", "PROJECT_FUNDS"],
        public_duty_status="not_applicable",
        organization_id="private-employer",
        organization_ownership_type="non_state_owned",
    )
    with get_duckdb_connection() as conn:
        transactions = (
            (
                "employer-to-spouse", employer_account, "测试民营工程公司", 0, 100000,
                "测试配偶", SPOUSE_ACCOUNT, "2025-07-01", "10:00:00", 30,
            ),
            (
                "spouse-to-leader", SPOUSE_ACCOUNT, "测试配偶", 0, 70000,
                "测试领导", leader_account, "2025-07-02", "10:00:00", 31,
            ),
        )
        for tx in transactions:
            conn.execute(
                """INSERT INTO transactions (
                       transaction_id, project_id, source_file_id, source_row,
                       account_number, account_name, income_amount, expense_amount,
                       counterparty_name, counterparty_account, transaction_date,
                       transaction_time, transaction_summary, extraction_confidence,
                       verification_status
                   ) VALUES (?, ?, 'employer-trace-source', ?, ?, ?, ?, ?, ?, ?, ?, ?,
                             '往来款', 0.99, 'auto_pass')""",
                [tx[0], PROJECT_ID, tx[9], tx[1], tx[2], tx[3], tx[4], tx[5], tx[6], tx[7], tx[8]],
            )
    settings_service.update({"enable_organization_fund_fact_detector": True})
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
        enhancement_options={"graph_depth": 3, "trace_window_days": 7},
    )

    result = analysis_orchestrator.run(context)
    clues = clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])
    assert result["enhanced_clues_count"] == 2
    assert sorted(path["level"] for clue in clues for path in clue["fund_paths"]) == [1, 2]
    traced = next(clue for clue in clues if "GRAPH_ENGINE" in clue["source_engines"])
    assert traced["transactions"] == ["employer-to-spouse", "spouse-to-leader"]
    assert traced["fund_paths"][0]["account_chain"] == [
        employer_account, SPOUSE_ACCOUNT, leader_account,
    ]


def test_subject_context_migrations_are_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_sqlite_migrations()
    run_duckdb_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {"subject_enhanced_profiles", "subject_authority_periods", "case_duty_events"} <= tables
    with get_duckdb_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM unified_clue_results").fetchone()[0] == 0


def test_profile_versions_and_effective_periods_are_preserved(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    first = _save_profile()
    second = _save_profile("2020-01-01", "2020-12-31")
    assert first["profile_version"] == 1
    assert second["profile_version"] == 2
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            "SELECT profile_version, is_active FROM subject_enhanced_profiles WHERE project_id = ? ORDER BY profile_version",
            (PROJECT_ID,),
        ).fetchall()
    assert [(row[0], row[1]) for row in rows] == [(1, 0), (2, 1)]
    resolved = subject_profile_service.resolve(PROJECT_ID, LEADER_ID)
    assert resolved["role_applicable"] is False
    assert "主体任职时间与项目调查期间不重合" in resolved["missing_fields"]


def test_enhanced_slice_finds_path_to_spouse_and_keeps_counterevidence(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    profile = _save_profile()
    fund_context = _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
        enhancement_options={"graph_depth": 4, "trace_window_days": 30},
    )

    preview = analysis_orchestrator.preview(context)
    assert preview["main_subject_profile_complete"] is True
    assert preview["subject_enhanced_profile_present"] is True
    assert preview["enhanced_scenarios_count"] == 1
    assert preview["special_fund_context_status"] == "APPLICABLE"
    assert any(item.get("context_key") == fund_context["id"] for item in preview["special_fund_programs"])

    result = analysis_orchestrator.run(context)
    assert result["enhancement_applied"] is True
    assert result["special_fund_adapter_applied"] is True
    assert result["enhanced_clues_count"] == 1
    assert result["enhanced_scenarios"] == ["GOVERNMENT_PROJECT_FUND_TO_RELATED_ACCOUNT"]
    assert result["profile_version"] == profile["profile_version"]
    assert result["durations"]["default_analysis_duration"] >= 0

    clues = clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])
    assert len(clues) == 1
    clue = clues[0]
    assert clue["enhancement_applied"] is True
    assert clue["priority_score"] > clue["existing_base_score"]
    assert clue["enhanced_score"] <= 30
    assert clue["data_quality_score"] == 99.45
    assert 0 < clue["evidence_completeness_score"] < 100
    assert "contractor-to-spouse" in clue["transactions"]
    assert clue["related_entities"][0]["relationship"] == "配偶"
    assert clue["counterevidence"] == []
    assert "承包商与收款人主张存在真实借款，尚需核对借据及资金用途" in clue["normal_explanations"]
    assert clue["duty_event_context"][0]["correlation_score"] == 100.0
    assert "履职事项与专项资金登记的合同编号一致" in clue["duty_event_context"][0]["correlation_reasons"]
    assert clue["fund_nature_context"]["special_fund_program_id"] == fund_context["id"]
    assert clue["fund_nature_context"]["fund_policy_id"] == "policy-1"
    assert clue["fund_nature_context"]["beneficiary_qualification"] == "经审核符合项目资金拨付条件"
    assert clue["fund_nature_context"]["contract_id"] == "contract-1"
    assert any(item["fact_type"] == "SPECIAL_FUND_CONTEXT" for item in clue["supporting_facts"])
    assert any(item["fact_type"] == "ACCOUNT_OWNERSHIP" for item in clue["supporting_facts"])
    assert any(item["fact_type"] == "SUBJECT_RELATIONSHIP" for item in clue["supporting_facts"])
    assert "缺少合同及合同相对方核对" not in clue["missing_elements"]
    assert "专项资金项目、批次、用途或受益资格资料不完整" not in clue["missing_elements"]
    assert "缺少收款账户归属的原始材料或人工核对依据" in clue["missing_elements"]
    assert "主要对象与收款主体的关系有效时间尚未核对" in clue["missing_elements"]
    authority_fact = next(item for item in clue["supporting_facts"] if item["fact_type"] == "SUBJECT_AUTHORITY")
    authority_text = report_service._fact_text(authority_fact)
    assert "PROJECT_APPROVAL（2024-01-01至2026-12-31，已核实，可信度100%，依据：分工文件载明分管工程项目审批）" in authority_text
    assert "PROJECT_FUNDS（2024-01-01至2026-12-31，已核实，可信度95%，依据待补充）" in authority_text
    assert "缺少管理资金或资源范围的原始材料或来源说明" in clue["missing_elements"]
    duty_fact = next(item for item in clue["supporting_facts"] if item["fact_type"] == "DUTY_EVENT")
    duty_text = report_service._fact_text(duty_fact)
    assert "测试工程项目付款审批（2025-02-28至2025-02-28" in duty_text
    assert "合同：contract-1" in duty_text
    assert "验收或拨付依据：acceptance-1" in duty_text
    assert "来源材料：document-1" in duty_text
    assert "信息来源：客观材料" in duty_text
    assert "依据说明：项目付款审批表载明由测试领导审核" in duty_text
    assert "履职事项与专项资金登记的合同编号一致" in duty_text
    assert clue["source_engines"] == ["LEGACY_SPECIAL_FUND_ENGINE", "PROFILE_ENHANCED_ENGINE", "GRAPH_ENGINE"]
    report_text = report_service._enhanced_clue_text(clue)
    assert "主体画像版本：1" in report_text
    assert "检测来源：LEGACY_SPECIAL_FUND_ENGINE、PROFILE_ENHANCED_ENGINE、GRAPH_ENGINE" in report_text
    assert f"来源规则：{'、'.join(clue['source_rule_ids'])}" in report_text
    assert "涉及交易：contractor-to-spouse" in report_text
    assert "材料覆盖程度：" in report_text
    assert "原始流水质量：99.45" in report_text

    rerun = profile_enhancement_service.run(context, result["analysis_config_snapshot_id"])
    assert rerun["clue_count"] == 1
    assert len(clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])) == 1

    reviewed = clue_merge_service.review(PROJECT_ID, clue["id"], "explained", "已提交借据，仍需核对实际资金用途")
    assert reviewed["review_status"] == "explained"
    assert reviewed["review_conclusion"] == "已提交借据，仍需核对实际资金用途"
    assert reviewed["manual_counterevidence"][0]["fact_type"] == "MANUAL_NORMAL_EXPLANATION"
    assert reviewed["adjusted_priority_score"] < reviewed["original_priority_score"]
    with get_sqlite_connection() as conn:
        actions = {row[0] for row in conn.execute("SELECT action_type FROM operation_logs WHERE project_id = ?", (PROJECT_ID,)).fetchall()}
    assert {"SUBJECT_PROFILE_CONFIRMED", "SPECIAL_FUND_CONTEXT_LINKED", "ENHANCED_SCAN_COMPLETED", "CLUE_REVIEWED"} <= actions


def test_enhanced_scan_reuses_trace_for_transactions_hit_by_multiple_rules(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile()
    _save_special_fund_context()
    _enable_slice()
    original_list = legacy_special_fund_adapter.list_anomalies
    original_trace = flow_service.trace_multi_level
    trace_calls: list[str] = []

    def duplicated_anomalies(project_id: str, snapshot_id: str | None = None) -> list[dict]:
        rows = original_list(project_id, snapshot_id)
        return [*rows, *rows]

    def counted_trace(project_id: str, transaction_id: str, **kwargs):
        trace_calls.append(transaction_id)
        return original_trace(project_id, transaction_id, **kwargs)

    monkeypatch.setattr(legacy_special_fund_adapter, "list_anomalies", duplicated_anomalies)
    monkeypatch.setattr(flow_service, "trace_multi_level", counted_trace)
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    result = analysis_orchestrator.run(context)

    assert trace_calls
    assert len(trace_calls) == len(set(trace_calls))
    assert result["enhanced_clues_count"] == 1
    assert result["durations"]["graph_trace_duration"] >= 0
    assert result["durations"]["result_merge_duration"] >= 0


def test_low_confidence_pending_authority_and_relationship_do_not_receive_full_scores(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    profile = _save_profile()
    _save_special_fund_context()
    with get_sqlite_connection() as conn:
        conn.execute(
            "UPDATE subject_authority_periods SET confidence = 0.2, verification_status = 'pending' WHERE profile_id = ?",
            (profile["id"],),
        )
        conn.execute(
            "UPDATE entity_relations SET confidence = 0.5, verification_status = 'pending' WHERE id = 'relation-spouse'",
        )
        conn.execute(
            "UPDATE subject_enhanced_profiles SET public_duty_confidence = 0.2 WHERE id = ?",
            (profile["id"],),
        )
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )

    result = analysis_orchestrator.run(context)
    clue = clue_merge_service.list(PROJECT_ID, result["analysis_config_snapshot_id"])[0]

    assert clue["authority_relevance_score"] == 13.0
    assert clue["relationship_score"] == 22.75
    assert clue["legal_applicability_confidence"] == 16.0
    assert clue["enhanced_score"] < 20.0
    assert "相关职权依据可信度不足或尚待人工核实" in clue["missing_elements"]
    assert "收款账户归属或其与主要对象的关系依据仍需核实" in clue["missing_elements"]
    assert any("材料覆盖不足" in item and "不能作为确定性结论" in item for item in clue["missing_elements"])


def test_verified_evidence_keeps_full_enhancement_scores():
    assert profile_enhancement_service._strongest_evidence_score([
        {"verification_status": "verified", "confidence": 1.0},
    ]) == 100.0
    assert profile_enhancement_service._strongest_evidence_score([
        {"verification_status": "excluded", "confidence": 1.0},
    ]) == 0.0


def test_evidence_completeness_uses_material_dimensions_and_missing_items():
    assert profile_enhancement_service._normalized_percent(0.9) == 90.0
    assert profile_enhancement_service._normalized_percent(90) == 90.0
    assert profile_enhancement_service._normalized_percent("invalid") == 0.0
    assert profile_enhancement_service._evidence_completeness_score(
        authority_score=100,
        relationship_score=100,
        event_score=100,
        fund_completeness=100,
        source_coverage=100,
        missing_count=0,
    ) == 100.0
    assert profile_enhancement_service._evidence_completeness_score(
        authority_score=20,
        relationship_score=30,
        event_score=40,
        fund_completeness=50,
        source_coverage=25,
        missing_count=4,
    ) == 22.25
    assert profile_enhancement_service._quality_limitations(
        evidence_score=80,
        data_quality_score=90,
    ) == []
    limitations = profile_enhancement_service._quality_limitations(
        evidence_score=40,
        data_quality_score=50,
    )
    assert any("只能作为待核线索" in item for item in limitations)
    assert any("不能作为确定性结论" in item for item in limitations)
    saved_warning = "材料覆盖不足（75分），当前结果不能作为确定性结论，需先补齐关键依据"
    assert report_service._enhanced_quality_warning({
        "data_quality_score": 99,
        "evidence_completeness_score": 99,
        "missing_elements": [saved_warning],
    }) == saved_warning


def test_transaction_data_quality_uses_real_transaction_fields(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    assert profile_enhancement_service._transaction_data_quality(PROJECT_ID, ["fund-in"]) == 99.45
    with get_duckdb_connection() as conn:
        conn.execute(
            """UPDATE transactions
               SET extraction_confidence = 0.4,
                   verification_status = 'needs_review',
                   counterparty_name = NULL,
                   counterparty_account = NULL,
                   source_file_id = '',
                   source_row = NULL
               WHERE project_id = ? AND transaction_id = 'fund-in'""",
            [PROJECT_ID],
        )
    assert profile_enhancement_service._transaction_data_quality(PROJECT_ID, ["fund-in"]) < 60
    assert profile_enhancement_service._transaction_data_quality(PROJECT_ID, ["not-found"]) == 0.0


def test_enhanced_report_adds_optional_section_without_changing_standard_report(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile()
    _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
        enhancement_options={"graph_depth": 4, "trace_window_days": 30},
    )
    analysis_result = analysis_orchestrator.run(context)
    with get_sqlite_connection() as conn:
        conn.execute(
            """INSERT INTO project_analysis_state(project_id, data_version, analyzed_version, status, last_reason)
               VALUES (?, 2, 1, 'stale', 'new_import')
               ON CONFLICT(project_id) DO UPDATE SET data_version=2, analyzed_version=1, status='stale'""",
            (PROJECT_ID,),
        )

    standard_path = report_service.export_excel(PROJECT_ID, "综合报告")
    enhanced_path = report_service.export_excel(PROJECT_ID, "主体增强综合报告")
    standard_book = load_workbook(standard_path, read_only=True)
    enhanced_book = load_workbook(enhanced_path, read_only=True)
    assert "主体增强重点线索" not in standard_book.sheetnames
    assert "主体增强重点线索" in enhanced_book.sheetnames
    overview = {row[0]: row[1] for row in enhanced_book["项目概览"].iter_rows(min_row=2, values_only=True)}
    assert overview["项目数据版本"] == 2
    assert overview["已分析数据版本"] == 1
    assert overview["最近成功分析快照"] == analysis_result["analysis_config_snapshot_id"]
    assert "风险分析完成到版本1" in overview["口径提示"]
    sheet = enhanced_book["主体增强重点线索"]
    assert sheet["A2"].value == "主体职权相关资金路径线索"
    assert sheet["B2"].value == "测试领导"
    assert sheet["D1"].value == "场景版本"
    assert sheet["E1"].value == "主体画像版本"
    assert sheet["F2"].value == analysis_result["analysis_config_snapshot_id"]
    assert "PROFILE_ENHANCED_ENGINE" in sheet["G2"].value
    assert sheet["H1"].value == "流转异常程度"
    assert sheet["I1"].value == "资金性质判断把握"
    assert sheet["J1"].value == "材料覆盖程度"
    assert sheet["K1"].value == "原始流水质量"
    assert sheet["K2"].value == 99.45
    assert sheet["L1"].value == "使用限制"
    assert "仍不得替代人工认定" in sheet["L2"].value
    assert "待核对正常解释" in [cell.value for cell in sheet[1]]

    docx_path = report_service.export_docx(PROJECT_ID, "主体增强综合报告")
    document = Document(docx_path)
    text = "\n".join(paragraph.text for paragraph in document.paragraphs)
    assert "主体身份与职权增强线索" in text
    assert "支持依据" in text
    assert "正常解释或反向依据" in text
    assert "待核对正常解释" in text
    assert "主体画像版本：1" in text
    assert "检测来源：LEGACY_SPECIAL_FUND_ENGINE、PROFILE_ENHANCED_ENGINE、GRAPH_ENGINE" in text
    assert "流转异常程度：" in text
    assert "资金性质判断把握：" in text
    assert "材料覆盖程度：" in text
    assert "原始流水质量：99.45" in text
    assert "使用限制：现有材料可用于继续核查，仍不得替代人工认定" in text
    assert "项目数据版本：2" in text
    assert "风险分析完成到版本1" in text
    with get_sqlite_connection() as conn:
        log = conn.execute(
            """SELECT detail_json FROM operation_logs
               WHERE project_id = ? AND action_type = 'EXPORT_REPORT'
               ORDER BY created_at DESC, id DESC LIMIT 1""",
            (PROJECT_ID,),
        ).fetchone()
    detail = json.loads(log["detail_json"])
    assert detail["analysis_is_stale"] is True
    assert detail["data_version"] == 2
    assert detail["analyzed_version"] == 1
    assert detail["latest_completed_snapshot_id"] == analysis_result["analysis_config_snapshot_id"]


def test_enhanced_mode_rejects_non_overlapping_role_before_running_rules(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile("2020-01-01", "2020-12-31")
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
    )
    try:
        analysis_orchestrator.run(context)
    except ValueError as exc:
        assert "任职时间" in str(exc)
    else:
        raise AssertionError("任职时间不重合时不得运行主体增强扫描")
    with get_duckdb_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM risk_clues WHERE project_id = ?", [PROJECT_ID]).fetchone()[0] == 0


def test_enhanced_slice_does_not_flag_unrelated_destination(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    _save_profile()
    _save_special_fund_context()
    _enable_slice()
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id=LEADER_ID,
        enhancement_options={"include_related_persons": False},
    )
    result = analysis_orchestrator.run(context)
    assert result["enhancement_applied"] is True
    assert result["enhanced_clues_count"] == 0
    assert "未发现" in result["enhanced_scan_reason"]


def test_subject_profile_option_catalog_covers_the_required_contract():
    catalog = subject_profile_option_catalog()
    subject_values = {item["value"] for item in catalog["subject_types"]}
    authority_values = {item["value"] for group in catalog["authority_groups"] for item in group["options"]}
    resource_values = {item["value"] for group in catalog["resource_groups"] for item in group["options"]}

    assert subject_values == {item.value for item in SubjectType}
    assert authority_values == AUTHORITY_TAGS
    assert resource_values == RESOURCE_TAGS
    assert {"BRIBERY_GIVER", "PUBLIC_INSTITUTION_MANAGER"} <= subject_values
    assert {"ADMINISTRATIVE_LICENSE", "PERSONNEL_APPOINTMENT", "SEAL_MANAGEMENT"} <= authority_values
    assert {"LAND_RESOURCES", "PERSONNEL_RESOURCES", "LOAN_RESOURCES"} <= resource_values


def test_duty_event_matching_rejects_undated_unrelated_and_excluded_events():
    trace = {"source_transaction": {"transaction_date": "2025-03-01"}}
    path = {
        "outflow": {"transaction_date": "2025-03-03"},
        "transaction_ids": ["outflow-1"],
    }
    anomaly = {"involved_transactions": ["source-1"]}
    events = [
        {
            "id": "undated-unrelated",
            "event_type": "PERSONNEL_APPOINTMENT",
            "event_name": "人事事项",
            "verification_status": "verified",
        },
        {
            "id": "excluded-relevant",
            "event_type": "PROJECT_APPROVAL",
            "event_name": "已排除事项",
            "event_date": "2025-03-02",
            "verification_status": "excluded",
        },
        {
            "id": "invalid-date",
            "event_type": "PROJECT_APPROVAL",
            "event_name": "日期错误事项",
            "event_date": "not-a-date",
            "verification_status": "verified",
        },
    ]

    matched = profile_enhancement_service._matching_events(
        events, trace, path, scenario=GOVERNMENT_SCENARIO, anomaly=anomaly,
    )

    assert matched == []


def test_duty_event_matching_explains_context_and_explicit_transaction_links():
    trace = {"source_transaction": {"transaction_date": "2025-03-01"}}
    path = {
        "outflow": {"transaction_date": "2025-03-03"},
        "transaction_ids": ["outflow-1"],
    }
    anomaly = {"involved_transactions": ["source-1"]}
    fund_context = {"project_name": "测试工程项目", "contract_id": "contract-1"}
    events = [
        {
            "id": "context-linked",
            "event_type": "PROJECT_APPROVAL",
            "event_name": "工程付款审批",
            "event_date": "2025-03-02",
            "project_name": "测试工程项目",
            "contract_id": "contract-1",
            "verification_status": "verified",
        },
        {
            "id": "explicit-linked",
            "event_type": "PERSONNEL_APPOINTMENT",
            "event_name": "人工明确关联事项",
            "related_transaction_ids": ["outflow-1"],
            "verification_status": "verified",
        },
    ]

    matched = profile_enhancement_service._matching_events(
        events, trace, path, scenario=GOVERNMENT_SCENARIO,
        anomaly=anomaly, fund_context=fund_context,
    )

    assert [item["id"] for item in matched] == ["context-linked", "explicit-linked"]
    assert matched[0]["correlation_score"] == 100.0
    assert "履职事项与专项资金登记的合同编号一致" in matched[0]["correlation_reasons"]
    assert matched[1]["correlation_score"] == 60.0
    assert matched[1]["correlation_reasons"] == ["履职事项明确关联了本线索中的流水"]


def test_new_profile_rejects_unknown_tags_and_invalid_periods(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="未知的职权标签"):
        _save_profile(authority_tags=["MISSPELLED_AUTHORITY"])
    with pytest.raises(ValueError, match="开始日期不能晚于结束日期"):
        _save_profile("2026-01-01", "2025-01-01")


def test_periods_inherit_profile_dates_and_keep_item_evidence(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    saved = subject_profile_service.save_profile(PROJECT_ID, LEADER_ID, {
        "subject_type": "GOVERNMENT_LEADER",
        "position_name": "分管财政资金",
        "role_start_date": "2024-02-01",
        "role_end_date": "2025-11-30",
        "verification_status": "verified",
        "authorities": [{
            "authority_tag": "FISCAL_FUND_ALLOCATION",
            "confidence": 0.85,
            "verification_status": "pending",
            "information_nature": "objective_record",
            "source_id": "doc-8",
            "source_text": "分工文件第8页",
            "created_by": "reviewer-1",
        }],
        "resources": [{"resource_tag": "PUBLIC_FUNDS", "confidence": 0.8}],
    })

    authority = saved["authorities"][0]
    resource = saved["resources"][0]
    assert (authority["valid_from"], authority["valid_to"]) == ("2024-02-01", "2025-11-30")
    assert authority["source_id"] == "doc-8"
    assert authority["source_text"] == "分工文件第8页"
    assert authority["created_by"] == "reviewer-1"
    assert (resource["valid_from"], resource["valid_to"]) == ("2024-02-01", "2025-11-30")


def test_historical_custom_tag_can_be_resaved_without_allowing_new_typos(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    first = _save_profile()
    with get_sqlite_connection() as conn:
        conn.execute(
            "UPDATE subject_authority_periods SET authority_tag = 'LEGACY_CUSTOM_POWER' WHERE profile_id = ? AND authority_tag = 'PROJECT_APPROVAL'",
            (first["id"],),
        )
    historical = subject_profile_service.get_profile(PROJECT_ID, LEADER_ID)
    saved = subject_profile_service.save_profile(PROJECT_ID, LEADER_ID, {
        **historical,
        "authorities": historical["authorities"],
        "resources": historical["resources"],
        "duty_events": historical["duty_events"],
    })
    assert "LEGACY_CUSTOM_POWER" in {item["authority_tag"] for item in saved["authorities"]}


def test_duty_event_validation_rejects_invalid_type_dates_confidence_and_empty_basis(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    base = {
        "event_type": "PROJECT_APPROVAL",
        "event_name": "测试事项",
        "event_date": "2025-03-01",
        "verification_status": "verified",
        "confidence": 0.9,
    }
    cases = [
        ({**base, "event_type": "UNKNOWN_EVENT"}, "未知的履职事项类型"),
        ({**base, "event_end_date": "2025-02-01"}, "开始日期不能晚于结束日期"),
        ({**base, "confidence": 1.2}, "可信度必须在0到1之间"),
        ({**base, "verification_status": "wrong"}, "核实状态无效"),
        ({**base, "event_date": ""}, "至少需要日期、项目、合同或关联流水中的一项依据"),
    ]
    for event, message in cases:
        with pytest.raises(ValueError, match=message):
            subject_profile_service.save_profile(PROJECT_ID, LEADER_ID, {
                "subject_type": "GOVERNMENT_LEADER",
                "position_name": "分管工程",
                "role_start_date": "2024-01-01",
                "role_end_date": "2026-01-01",
                "authorities": [{"authority_tag": "PROJECT_APPROVAL"}],
                "resources": [],
                "duty_events": [event],
            })


def test_historical_custom_duty_event_type_can_be_resaved(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    profile = _save_profile()
    with get_sqlite_connection() as conn:
        conn.execute(
            "UPDATE case_duty_events SET event_type = 'LEGACY_CUSTOM_EVENT' WHERE profile_id = ?",
            (profile["id"],),
        )
    historical = subject_profile_service.get_profile(PROJECT_ID, LEADER_ID)

    saved = subject_profile_service.save_profile(PROJECT_ID, LEADER_ID, {
        **historical,
        "authorities": historical["authorities"],
        "resources": historical["resources"],
        "duty_events": historical["duty_events"],
    })

    assert saved["duty_events"][0]["event_type"] == "LEGACY_CUSTOM_EVENT"
