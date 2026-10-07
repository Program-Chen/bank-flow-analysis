import json
from pathlib import Path

from app.core.config import settings
from app.db.duckdb import get_duckdb_connection, run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.models.analysis import ScenarioScope
from app.models.special_fund import LegacySpecialFundResult
from app.services.analysis_orchestrator import analysis_orchestrator
from app.services.analysis_config_service import analysis_config_service
from app.services.legacy_special_fund_adapter import (
    LEGACY_ALGORITHM_VERSION,
    LEGACY_RULE_ID,
    legacy_special_fund_adapter,
)
from app.services.risk_service import risk_service
from app.services.report_service import report_service
from app.services.settings_service import settings_service
from app.services.special_fund_context_service import special_fund_context_service
from app.services.special_fund_context_matcher import special_fund_context_matcher
from openpyxl import load_workbook


PROJECT_ID = "legacy-special-fund-project"
ACCOUNT_A = "6222000000000101"
ACCOUNT_B = "6222000000000102"
COLLECTOR_ACCOUNT = "6222000000000199"
GOLDEN_FIXTURE_PATH = Path(__file__).parent / "fixtures" / "golden_master" / "legacy_special_fund_adapter_v1.json"


def _setup_case(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '专项资金适配测试', 'LEGACY-SF')",
            (PROJECT_ID,),
        )
    rows = [
        ("fund-in", ACCOUNT_A, "2025-01-01", "09:00:00", 100000, 0, "测试县财政局", "9900000000000101", "乡村振兴专项资金", 1),
        ("a-to-b", ACCOUNT_A, "2025-01-02", "10:00:00", 0, 90000, "测试承包商", ACCOUNT_B, "工程款", 2),
        ("b-from-a", ACCOUNT_B, "2025-01-02", "10:00:00", 90000, 0, "项目账户", ACCOUNT_A, "工程款", 3),
        ("b-return-a", ACCOUNT_B, "2025-01-03", "11:00:00", 0, 60000, "项目账户", ACCOUNT_A, "退回款", 4),
    ]
    with get_duckdb_connection() as conn:
        for tx_id, account, tx_date, tx_time, income, expense, cp_name, cp_account, summary, source_row in rows:
            conn.execute(
                """
                INSERT INTO transactions (
                    transaction_id, project_id, source_file_id, source_row,
                    account_name, account_number, transaction_date, transaction_time,
                    income_amount, expense_amount, counterparty_name,
                    counterparty_account, transaction_summary,
                    extraction_confidence, verification_status
                ) VALUES (?, ?, 'legacy-source', ?, '测试账户', ?, ?, ?, ?, ?, ?, ?, ?, 0.99, 'auto_pass')
                """,
                [tx_id, PROJECT_ID, source_row, account, tx_date, tx_time, income, expense, cp_name, cp_account, summary],
            )


def _legacy_public_fund_row() -> dict:
    with get_duckdb_connection() as conn:
        row = conn.execute(
            """
            SELECT id, involved_transactions_json, calculation_detail_json
            FROM risk_clues WHERE project_id = ? AND rule_code = ?
            """,
            [PROJECT_ID, LEGACY_RULE_ID],
        ).fetchone()
    assert row is not None
    return {"id": row[0], "transactions_json": row[1], "detail_json": row[2]}


def test_rule_mapping_migration_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_sqlite_migrations()
    run_duckdb_migrations()
    run_duckdb_migrations()

    with get_sqlite_connection() as conn:
        mapping = conn.execute(
            "SELECT * FROM legacy_special_fund_rule_mapping WHERE legacy_rule_id = ?",
            (LEGACY_RULE_ID,),
        ).fetchone()
        count = conn.execute("SELECT COUNT(*) FROM legacy_special_fund_rule_mapping").fetchone()[0]
    assert count == 1
    assert mapping["legacy_algorithm_version"] == LEGACY_ALGORITHM_VERSION
    assert mapping["new_scenario_id"] == "SPECIAL_FUND_CONTEXT_ATTENTION"


def test_adapter_preserves_legacy_result_and_does_not_duplicate_rule_execution(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    risk_service.run_rules(PROJECT_ID)
    old = _legacy_public_fund_row()
    with get_duckdb_connection() as conn:
        risk_count_before = conn.execute(
            "SELECT COUNT(*) FROM risk_clues WHERE project_id = ?", [PROJECT_ID]
        ).fetchone()[0]

    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_TEST",
    )
    anomalies = legacy_special_fund_adapter.run(context, "snapshot-1")

    assert len(anomalies) == 1
    anomaly = anomalies[0]
    assert anomaly.legacy_result_id == old["id"]
    assert anomaly.legacy_rule_id == LEGACY_RULE_ID
    assert anomaly.legacy_algorithm_version == LEGACY_ALGORITHM_VERSION
    assert anomaly.involved_transactions == ["fund-in"]
    assert anomaly.total_amount == 100000
    assert "QUICK_IN_OUT" in anomaly.linked_default_rule_ids
    assert "RETURN_FLOW" in anomaly.linked_default_rule_ids
    assert anomaly.context_status == "INSUFFICIENT_DATA"
    assert "不代表交易违法或异常" in anomaly.description

    with get_duckdb_connection() as conn:
        risk_count_after = conn.execute(
            "SELECT COUNT(*) FROM risk_clues WHERE project_id = ?", [PROJECT_ID]
        ).fetchone()[0]
    assert risk_count_after == risk_count_before

    persisted = legacy_special_fund_adapter.list_anomalies(PROJECT_ID, "snapshot-1")
    assert len(persisted) == 1
    assert persisted[0]["legacy_result_id"] == old["id"]
    assert persisted[0]["involved_transactions"] == ["fund-in"]
    assert persisted[0]["result_origin"] == "LEGACY_ADAPTER"

    legacy_special_fund_adapter.run(context, "snapshot-1")
    assert len(legacy_special_fund_adapter.list_anomalies(PROJECT_ID, "snapshot-1")) == 1


def test_default_orchestrator_does_not_run_adapter_when_switches_are_off(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    context = analysis_orchestrator.build_context(PROJECT_ID)
    result = analysis_orchestrator.run(context)

    assert result["special_fund_adapter_applied"] is False
    assert result["special_fund_anomalies_count"] == 0
    assert legacy_special_fund_adapter.list_anomalies(PROJECT_ID) == []


def test_special_fund_scope_runs_adapter_when_feature_is_enabled(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    settings_service.update({"enable_legacy_special_fund_adapter": True})
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_ENTRY",
    )
    result = analysis_orchestrator.run(context)

    assert result["special_fund_adapter_applied"] is True
    assert result["special_fund_anomalies_count"] == 1
    anomalies = legacy_special_fund_adapter.list_anomalies(
        PROJECT_ID, result["analysis_config_snapshot_id"]
    )
    assert len(anomalies) == 1
    assert anomalies[0]["source_engine"] == "LEGACY_SPECIAL_FUND_ENGINE"
    with get_sqlite_connection() as conn:
        log = conn.execute(
            """
            SELECT action_type FROM operation_logs
            WHERE target_id = ? AND action_type = 'LEGACY_SPECIAL_FUND_ANALYSIS_CALLED'
            """,
            (result["analysis_config_snapshot_id"],),
        ).fetchone()
    assert log is not None


def test_all_applicable_needs_auto_activation_even_when_adapter_is_enabled(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    settings_service.update({"enable_legacy_special_fund_adapter": True})
    context = analysis_orchestrator.build_context(PROJECT_ID)
    result = analysis_orchestrator.run(context)
    assert result["special_fund_adapter_applied"] is False

    settings_service.update({"enable_special_fund_auto_activation": True})
    result = analysis_orchestrator.run(context)
    assert result["special_fund_adapter_applied"] is True
    assert result["special_fund_anomalies_count"] == 1


def test_detail_detectors_find_fast_out_and_return_flow_only_when_enabled(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    risk_service.run_rules(PROJECT_ID)
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_TEST",
    )

    baseline = legacy_special_fund_adapter.run(context, "snapshot-baseline")
    assert [item.anomaly_type for item in baseline] == ["SPECIAL_FUND_CONTEXT_IDENTIFIED"]

    settings_service.update({"enable_special_fund_detail_detectors": True})
    anomalies = legacy_special_fund_adapter.run(context, "snapshot-detail")
    by_type = {item.anomaly_type: item for item in anomalies}

    assert set(by_type) == {
        "SPECIAL_FUND_CONTEXT_IDENTIFIED",
        "SPECIAL_FUND_FAST_OUT",
        "SPECIAL_FUND_RETURN_FLOW",
    }
    assert set(by_type["SPECIAL_FUND_FAST_OUT"].involved_transactions) == {"fund-in", "a-to-b"}
    assert set(by_type["SPECIAL_FUND_RETURN_FLOW"].involved_transactions) == {
        "fund-in", "a-to-b", "b-return-a"
    }
    assert by_type["SPECIAL_FUND_FAST_OUT"].source_engine == "SPECIAL_FUND_DETAIL_ENGINE"
    assert by_type["SPECIAL_FUND_RETURN_FLOW"].result_origin == "DETAIL_DETECTOR"
    assert "不代表资金已被违规使用" in by_type["SPECIAL_FUND_FAST_OUT"].description
    assert "正常原因" in by_type["SPECIAL_FUND_RETURN_FLOW"].description
    assert {item["anomaly_type"] for item in legacy_special_fund_adapter.list_anomalies(PROJECT_ID)} == set(by_type)

    report_path = report_service.export_excel(PROJECT_ID, "主体增强综合报告")
    workbook = load_workbook(report_path, read_only=True)
    assert "专项资金异常事实" in workbook.sheetnames
    sheet = workbook["专项资金异常事实"]
    exported_types = {row[1] for row in sheet.iter_rows(min_row=2, values_only=True)}
    assert {"SPECIAL_FUND_CONTEXT_IDENTIFIED", "SPECIAL_FUND_FAST_OUT", "SPECIAL_FUND_RETURN_FLOW"} <= exported_types


def test_detail_detector_finds_multiple_beneficiary_accounts_concentrating_to_one_account(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    extra_rows = []
    for index in range(3):
        account = f"62220000000002{index:02d}"
        extra_rows.extend([
            (
                f"fund-in-{index}", account, f"2025-02-0{index + 1}", "09:00:00",
                50000, 0, "测试县财政局", f"99000000000002{index:02d}",
                "惠民补助专项资金", 20 + index * 2,
            ),
            (
                f"to-collector-{index}", account, f"2025-02-0{index + 1}", "12:00:00",
                0, 45000, "统一代办账户", COLLECTOR_ACCOUNT, "资金转付", 21 + index * 2,
            ),
        ])
    with get_duckdb_connection() as conn:
        for tx_id, account, tx_date, tx_time, income, expense, cp_name, cp_account, summary, source_row in extra_rows:
            conn.execute(
                """
                INSERT INTO transactions (
                    transaction_id, project_id, source_file_id, source_row,
                    account_name, account_number, transaction_date, transaction_time,
                    income_amount, expense_amount, counterparty_name,
                    counterparty_account, transaction_summary,
                    extraction_confidence, verification_status
                ) VALUES (?, ?, 'legacy-source', ?, '测试账户', ?, ?, ?, ?, ?, ?, ?, ?, 0.99, 'auto_pass')
                """,
                [tx_id, PROJECT_ID, source_row, account, tx_date, tx_time, income, expense, cp_name, cp_account, summary],
            )

    risk_service.run_rules(PROJECT_ID)
    settings_service.update({"enable_special_fund_detail_detectors": True})
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_TEST",
    )
    anomalies = legacy_special_fund_adapter.run(context, "snapshot-concentration")
    concentrated = [item for item in anomalies if item.anomaly_type == "SPECIAL_FUND_CONCENTRATION"]

    assert len(concentrated) == 1
    anomaly = concentrated[0]
    assert anomaly.total_amount == 135000
    assert COLLECTOR_ACCOUNT in anomaly.involved_accounts
    assert len([item for item in anomaly.involved_accounts if item != COLLECTOR_ACCOUNT]) == 3
    assert set(anomaly.involved_transactions) == {
        "fund-in-0", "fund-in-1", "fund-in-2",
        "to-collector-0", "to-collector-1", "to-collector-2",
    }
    assert "统一代办" in anomaly.description


def test_special_fund_anomaly_review_is_saved_and_audited(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    risk_service.run_rules(PROJECT_ID)
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_TEST",
    )
    anomaly = legacy_special_fund_adapter.run(context, "snapshot-review")[0]

    reviewed = legacy_special_fund_adapter.review(
        PROJECT_ID,
        anomaly.id,
        "explained",
        "经核对属于按合同退回的项目结余款，付款凭证待归档。",
    )

    assert reviewed["review_status"] == "explained"
    assert "合同退回" in reviewed["review_conclusion"]
    assert reviewed["original_priority_score"] == reviewed["confidence"] * 100
    assert reviewed["review_priority_score"] == reviewed["original_priority_score"] - 15
    assert reviewed["manual_counterevidence"][0]["fact_type"] == "MANUAL_NORMAL_EXPLANATION"
    persisted = legacy_special_fund_adapter.list_anomalies(PROJECT_ID, "snapshot-review")[0]
    assert persisted["review_status"] == "explained"
    rerun = legacy_special_fund_adapter.run(context, "snapshot-review-next")
    inherited = legacy_special_fund_adapter.list_anomalies(PROJECT_ID, "snapshot-review-next")
    matching = next(item for item in inherited if item["anomaly_type"] == anomaly.anomaly_type)
    assert rerun
    assert matching["review_status"] == "explained"
    assert "合同退回" in matching["review_conclusion"]
    with get_sqlite_connection() as conn:
        log = conn.execute(
            """SELECT action_type, detail_json FROM operation_logs
               WHERE target_id = ? AND action_type = 'SPECIAL_FUND_ANOMALY_REVIEWED'""",
            (anomaly.id,),
        ).fetchone()
    assert log is not None
    assert "explained" in log["detail_json"]
    with get_sqlite_connection() as conn:
        counterevidence_log = conn.execute(
            """SELECT 1 FROM operation_logs
               WHERE target_id = ? AND action_type = 'COUNTEREVIDENCE_ADDED'""",
            (anomaly.id,),
        ).fetchone()
    assert counterevidence_log is not None


def test_special_fund_context_is_matched_to_base_and_detail_anomalies(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    context_record = special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "测试县乡村振兴专项资金",
        "fund_type": "RURAL_REVITALIZATION",
        "fund_source": "测试县财政局",
        "paid_amount": 100000,
        "payment_date": "2025-01-01",
        "data_completeness": 0.95,
        "verification_status": "verified",
    })
    risk_service.run_rules(PROJECT_ID)
    settings_service.update({"enable_special_fund_detail_detectors": True})
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_TEST",
    )

    anomalies = legacy_special_fund_adapter.run(context, "snapshot-context-match")

    assert len(anomalies) == 3
    assert all(item.special_fund_program_id == context_record["id"] for item in anomalies)
    assert all(item.special_fund_program_name == "测试县乡村振兴专项资金" for item in anomalies)
    assert all(item.context_status == "APPLICABLE" for item in anomalies)
    assert all(item.fund_context_confidence >= 0.3 for item in anomalies)
    assert any("登记支付日期" in reason for reason in anomalies[0].fund_context_reasons)
    persisted = legacy_special_fund_adapter.list_anomalies(PROJECT_ID, "snapshot-context-match")
    assert all(item["special_fund_program_id"] == context_record["id"] for item in persisted)
    assert all(item["fund_context_reasons"] for item in persisted)
    assert all(item["evidence_completeness_score"] == 95 for item in persisted)
    assert all("缺少拨付文件、审批表或政策依据的原始材料" in item["missing_elements"] for item in persisted)
    assert all("缺少受益人或收款主体及其资格资料" in item["missing_elements"] for item in persisted)
    assert all(item["normal_explanation_candidates"] for item in persisted)
    assert any(
        "缺少后续收款账户实际控制关系和最终资金用途材料" in item["missing_elements"]
        for item in persisted
    )


def test_unrelated_special_fund_context_is_not_forced_onto_anomaly(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "无关教育补助",
        "fund_type": "EDUCATION_FUNDS",
        "fund_source": "其他单位",
        "paid_amount": 999,
        "payment_date": "2024-01-01",
        "data_completeness": 0.95,
        "verification_status": "verified",
    })
    risk_service.run_rules(PROJECT_ID)
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_TEST",
    )

    anomaly = legacy_special_fund_adapter.run(context, "snapshot-context-no-match")[0]

    assert anomaly.special_fund_program_id is None
    assert anomaly.special_fund_program_name is None
    assert anomaly.fund_context_confidence == 0
    assert anomaly.fund_context_reasons == []
    assert anomaly.context_status == "INSUFFICIENT_DATA"
    persisted = legacy_special_fund_adapter.list_anomalies(PROJECT_ID, "snapshot-context-no-match")[0]
    assert persisted["evidence_completeness_score"] == 0
    assert persisted["missing_elements"][0] == "缺少可核对的专项资金项目、拨付批次和用途资料"


def test_context_matcher_does_not_bind_on_date_and_amount_alone(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "同日期同金额但资金来源不同的项目",
        "fund_type": "OTHER_SPECIAL_FUNDS",
        "fund_source": "完全不同的拨款单位",
        "paid_amount": 100000,
        "payment_date": "2025-01-01",
        "data_completeness": 0.95,
        "verification_status": "verified",
    })
    risk_service.run_rules(PROJECT_ID)
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_TEST",
    )
    legacy_input = legacy_special_fund_adapter.build_legacy_input(context, "date-amount-only")
    anomaly = legacy_special_fund_adapter.convert_result(
        legacy_special_fund_adapter.run_legacy_analysis(legacy_input)[0]
    )

    assert special_fund_context_matcher.match(PROJECT_ID, anomaly) is None


def test_context_matcher_refuses_ambiguous_identity_candidates(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    for name in ("乡村振兴资金甲批次", "乡村振兴资金乙批次"):
        special_fund_context_service.save(PROJECT_ID, {
            "fund_program_name": name,
            "fund_type": "RURAL_REVITALIZATION",
            "fund_source": "测试县财政局",
            "paid_amount": 100000,
            "payment_date": "2025-01-01",
            "data_completeness": 0.95,
            "verification_status": "verified",
        })
    risk_service.run_rules(PROJECT_ID)
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_TEST",
    )
    legacy_input = legacy_special_fund_adapter.build_legacy_input(context, "ambiguous-context")
    anomaly = legacy_special_fund_adapter.convert_result(
        legacy_special_fund_adapter.run_legacy_analysis(legacy_input)[0]
    )

    assert special_fund_context_matcher.match(PROJECT_ID, anomaly) is None


def test_each_anomaly_uses_its_matched_context_status_instead_of_project_global_status(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "完整但无关的教育资金",
        "fund_type": "EDUCATION_FUNDS",
        "fund_source": "其他单位",
        "paid_amount": 999,
        "payment_date": "2024-01-01",
        "data_completeness": 0.95,
        "verification_status": "verified",
    })
    matched_context = special_fund_context_service.save(PROJECT_ID, {
        "fund_program_name": "资料待补的乡村振兴资金",
        "fund_type": "RURAL_REVITALIZATION",
        "fund_source": "测试县财政局",
        "paid_amount": 100000,
        "payment_date": "2025-01-01",
        "data_completeness": 0.4,
        "verification_status": "verified",
    })
    assert special_fund_context_service.status(PROJECT_ID)["status"] == "APPLICABLE"
    risk_service.run_rules(PROJECT_ID)
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_TEST",
    )

    anomaly = legacy_special_fund_adapter.run(context, "snapshot-context-per-item")[0]

    assert anomaly.special_fund_program_id == matched_context["id"]
    assert anomaly.context_status == "INSUFFICIENT_DATA"
    persisted = legacy_special_fund_adapter.list_anomalies(PROJECT_ID, "snapshot-context-per-item")[0]
    assert persisted["context_status"] == "INSUFFICIENT_DATA"
    assert "缺少适用政策、文件文号或政策版本" in persisted["missing_elements"]
    assert "缺少受益人或收款主体及其资格资料" in persisted["missing_elements"]


def test_adapter_normalizes_dirty_historical_fields_without_splitting_identifiers():
    dirty = LegacySpecialFundResult(
        project_id=PROJECT_ID,
        analysis_config_snapshot_id="dirty-snapshot",
        legacy_result_id="legacy-dirty",
        legacy_rule_id=LEGACY_RULE_ID,
        legacy_rule_name="旧专项资金规则",
        risk_level="medium",
        confidence=0.7,
        involved_accounts="account-whole",
        involved_counterparties="counterparty-whole",
        involved_transactions="transaction-whole",
        legacy_thresholds="old-threshold-text",
        calculation_detail="old-detail-text",
        linked_default_rule_ids="RULE-WHOLE",
    )

    anomaly = legacy_special_fund_adapter.convert_result(dirty)

    assert anomaly.total_amount == 0
    assert anomaly.transaction_count == 1
    assert anomaly.involved_accounts == ["account-whole"]
    assert anomaly.involved_counterparties == ["counterparty-whole"]
    assert anomaly.involved_transactions == ["transaction-whole"]
    assert anomaly.linked_default_rule_ids == ["RULE-WHOLE"]
    assert anomaly.legacy_thresholds == {}
    assert "RULE-WHOLE" in anomaly.description


def test_legacy_json_deserialization_preserves_scalar_list_values_as_one_item():
    parsed = legacy_special_fund_adapter._deserialize_row({
        "involved_accounts_json": '"account-whole"',
        "involved_counterparties_json": '"counterparty-whole"',
        "involved_transactions_json": '"transaction-whole"',
        "rule_params_json": '"not-an-object"',
        "calculation_detail_json": "[]",
    })

    assert parsed["involved_accounts"] == ["account-whole"]
    assert parsed["involved_counterparties"] == ["counterparty-whole"]
    assert parsed["involved_transactions"] == ["transaction-whole"]
    assert parsed["rule_params"] == {}
    assert parsed["calculation_detail"] == {}


def test_special_fund_review_fingerprint_accepts_nested_legacy_identifiers():
    fingerprint = legacy_special_fund_adapter._review_fingerprint({
        "legacy_rule_id": LEGACY_RULE_ID,
        "anomaly_type": "SPECIAL_FUND_CONTEXT_IDENTIFIED",
        "involved_accounts": [{"old_account": 1}],
        "involved_transactions": [{"old_transaction": 2}],
        "special_fund_program_id": None,
    })

    assert len(fingerprint) == 64


def test_legacy_special_fund_adapter_matches_golden_master():
    legacy = LegacySpecialFundResult(
        project_id="golden-special-fund-project",
        analysis_config_snapshot_id="golden-snapshot",
        legacy_result_id="legacy-result-1",
        legacy_rule_id=LEGACY_RULE_ID,
        legacy_rule_name="专项或集体资金待核对",
        risk_level="medium",
        confidence=0.8,
        involved_accounts=[ACCOUNT_A],
        involved_counterparties=["测试县财政局"],
        involved_transactions=["fund-in"],
        legacy_thresholds={"explicit_phrase_min_amount": 1000, "government_entity_min_amount": 10000},
        calculation_detail={
            "total_amount": 100000,
            "transaction_count": 1,
            "matched_keywords": ["乡村振兴专项资金"],
            "trigger": "交易文本命中专项资金关键词",
        },
        linked_default_rule_ids=["QUICK_IN_OUT", "RETURN_FLOW"],
    )
    anomaly = legacy_special_fund_adapter.convert_result(legacy)
    actual = {
        "schema_version": 1,
        "legacy_algorithm_version": anomaly.legacy_algorithm_version,
        "legacy_rule_id": anomaly.legacy_rule_id,
        "scenario_id": anomaly.scenario_id,
        "anomaly_type": anomaly.anomaly_type,
        "title": anomaly.title,
        "description": anomaly.description,
        "risk_level": anomaly.risk_level,
        "confidence": anomaly.confidence,
        "total_amount": anomaly.total_amount,
        "transaction_count": anomaly.transaction_count,
        "involved_accounts": sorted(anomaly.involved_accounts),
        "involved_counterparties": sorted(anomaly.involved_counterparties),
        "involved_transactions": sorted(anomaly.involved_transactions),
        "linked_default_rule_ids": sorted(anomaly.linked_default_rule_ids),
        "legacy_thresholds": anomaly.legacy_thresholds,
        "supporting_facts": anomaly.supporting_facts,
        "result_origin": anomaly.result_origin,
        "source_engine": anomaly.source_engine,
    }

    expected = json.loads(GOLDEN_FIXTURE_PATH.read_text(encoding="utf-8"))
    assert actual == expected


def test_latest_completed_zero_result_snapshot_does_not_show_previous_special_fund_results(tmp_path, monkeypatch):
    _setup_case(tmp_path, monkeypatch)
    risk_service.run_rules(PROJECT_ID)
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        scenario_scope=ScenarioScope.SPECIAL_FUND_ONLY,
        compatibility_source="LEGACY_SPECIAL_FUND_TEST",
    )
    legacy_special_fund_adapter.run(context, "snapshot-with-results")
    assert legacy_special_fund_adapter.list_anomalies(PROJECT_ID, "snapshot-with-results")

    empty_snapshot = analysis_config_service.create_snapshot(
        context,
        risk_params={},
        feature_flags={},
        config_versions={},
    )
    analysis_config_service.complete_snapshot(
        PROJECT_ID,
        empty_snapshot["id"],
        result_summary={"risk_count": 0, "special_fund_anomalies_count": 0, "enhanced_clues_count": 0},
        durations={},
    )

    assert legacy_special_fund_adapter.list_anomalies(PROJECT_ID) == []
    assert legacy_special_fund_adapter.list_anomalies(PROJECT_ID, "snapshot-with-results")
