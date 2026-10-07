from app.api.analysis import restore_analysis_config_snapshot
from app.api.risks import RiskRunRequest, run_risks
from app.core.config import settings
from app.db.duckdb import get_duckdb_connection, run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.models.analysis import AnalysisMode
from app.services.analysis_config_service import analysis_config_service
from app.services.analysis_orchestrator import analysis_orchestrator
from app.services.risk_service import DEFAULT_RISK_PARAMS, risk_service
from app.services.settings_service import settings_service
from app.services.report_service import report_service
from app.services.legacy_special_fund_adapter import legacy_special_fund_adapter
from app.services.clue_merge_service import clue_merge_service


PROJECT_ID = "analysis-mode-project"


def _setup_project(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '分析模式测试', 'ANALYSIS-MODE')",
            (PROJECT_ID,),
        )


def test_analysis_config_migration_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_sqlite_migrations()

    with get_sqlite_connection() as conn:
        table_count = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type = 'table' AND name = 'analysis_config_snapshots'"
        ).fetchone()[0]
        migration_count = conn.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE filename = '027_analysis_config_snapshots_sqlite.sql'"
        ).fetchone()[0]

    assert table_count == 1
    assert migration_count == 1


def test_analysis_config_deserialization_tolerates_wrong_historical_json_types():
    snapshot = analysis_config_service._deserialize({
        "enhancement_options_json": '"invalid-options"',
        "feature_flags_json": "[]",
        "risk_params_json": "not-json",
        "config_versions_json": "null",
        "result_summary_json": '{"risk_count": 2}',
        "durations_json": '{"total_duration": 1.25}',
        "enable_special_fund_context": 1,
    })

    assert snapshot["enhancement_options"] == {}
    assert snapshot["feature_flags"] == {}
    assert snapshot["risk_params"] == {}
    assert snapshot["config_versions"] == {}
    assert snapshot["result_summary"] == {"risk_count": 2}
    assert snapshot["durations"] == {"total_duration": 1.25}
    assert snapshot["enable_special_fund_context"] is True


def test_default_orchestrator_preserves_rule_params_and_saves_snapshot(tmp_path, monkeypatch):
    _setup_project(tmp_path, monkeypatch)
    captured = {}

    def fake_run_rules(project_id: str, params: dict | None = None) -> dict:
        captured["project_id"] = project_id
        captured["params"] = params
        return {"risk_count": 3, "params": params}

    monkeypatch.setattr(risk_service, "run_rules", fake_run_rules)
    context = analysis_orchestrator.build_context(PROJECT_ID, compatibility_source="TEST_DEFAULT")
    result = analysis_orchestrator.run(context, risk_params={"quick_in_out_min_amount": 88000})

    assert captured["project_id"] == PROJECT_ID
    assert captured["params"]["quick_in_out_min_amount"] == 88000
    assert set(captured["params"]) == set(DEFAULT_RISK_PARAMS)
    assert result["analysis_mode"] == "DEFAULT_ANALYSIS"
    assert result["enhancement_applied"] is False
    assert result["main_subject_id"] is None
    assert result["enhanced_scenarios"] == []

    snapshot = analysis_config_service.get_snapshot(PROJECT_ID, result["analysis_config_snapshot_id"])
    assert snapshot is not None
    assert snapshot["analysis_mode"] == "DEFAULT_ANALYSIS"
    assert snapshot["compatibility_source"] == "TEST_DEFAULT"
    assert snapshot["risk_params"]["quick_in_out_min_amount"] == 88000
    assert snapshot["run_status"] == "COMPLETED"
    assert snapshot["result_summary"]["risk_count"] == 3
    assert snapshot["durations"]["total_duration"] >= 0
    assert snapshot["completed_at"]
    with get_sqlite_connection() as conn:
        log = conn.execute(
            "SELECT action_type, detail_json FROM operation_logs WHERE target_id = ?",
            (snapshot["id"],),
        ).fetchone()
    assert log["action_type"] == "ANALYSIS_MODE_SELECTED"
    assert "6222" not in log["detail_json"]

    restored = restore_analysis_config_snapshot(PROJECT_ID, snapshot["id"])
    assert restored["risk_params"]["quick_in_out_min_amount"] == 88000
    with get_sqlite_connection() as conn:
        restore_log = conn.execute(
            """SELECT action_type FROM operation_logs
               WHERE target_id = ? AND action_type = 'ANALYSIS_CONFIG_RESTORED'""",
            (snapshot["id"],),
        ).fetchone()
    assert restore_log is not None


def test_report_context_pins_all_extended_results_to_header_snapshot(tmp_path, monkeypatch):
    _setup_project(tmp_path, monkeypatch)
    context = analysis_orchestrator.build_context(PROJECT_ID)
    snapshot = analysis_config_service.create_snapshot(
        context,
        risk_params={},
        feature_flags={},
        config_versions={},
    )
    analysis_config_service.complete_snapshot(
        PROJECT_ID,
        snapshot["id"],
        result_summary={"risk_count": 0, "special_fund_anomalies_count": 0, "enhanced_clues_count": 0},
        durations={},
    )
    calls = []
    monkeypatch.setattr(risk_service, "list_risks", lambda project_id: [])
    monkeypatch.setattr(
        legacy_special_fund_adapter,
        "list_anomalies",
        lambda project_id, snapshot_id=None: calls.append(("special", snapshot_id)) or [],
    )
    monkeypatch.setattr(
        clue_merge_service,
        "list",
        lambda project_id, snapshot_id=None: calls.append(("enhanced", snapshot_id)) or [],
    )

    result = report_service._build_report_context(PROJECT_ID)

    assert result["latest_completed_snapshot_id"] == snapshot["id"]
    assert calls == [("special", snapshot["id"]), ("enhanced", snapshot["id"])]


def test_report_text_formatting_tolerates_dirty_historical_values():
    special_text = report_service._special_fund_text({
        "title": "专项资金核查",
        "fund_context_confidence": "invalid",
    })
    enhanced_text = report_service._enhanced_clue_text({
        "title": "主体增强核查",
        "supporting_facts": "单条支持依据",
        "counterevidence": [12, {"fact": "存在正常解释"}],
        "normal_explanations": ["待核对合同"],
        "missing_elements": ["contract", 3],
    })

    assert "项目匹配把握：0%" in special_text
    assert "支持依据：单条支持依据" in enhanced_text
    assert "正常解释或反向依据：12；存在正常解释" in enhanced_text
    assert "待核对正常解释：待核对合同" in enhanced_text
    assert "尚缺材料：contract；3" in enhanced_text


def test_failed_analysis_snapshot_records_stage_without_sensitive_error_text(tmp_path, monkeypatch):
    _setup_project(tmp_path, monkeypatch)

    def fail_run_rules(project_id: str, params: dict | None = None) -> dict:
        raise RuntimeError("账号6222000000000001处理失败")

    monkeypatch.setattr(risk_service, "run_rules", fail_run_rules)
    context = analysis_orchestrator.build_context(PROJECT_ID)
    try:
        analysis_orchestrator.run(context)
    except RuntimeError:
        pass
    else:
        raise AssertionError("分析异常必须继续抛给现有错误处理流程")

    snapshot = analysis_config_service.list_snapshots(PROJECT_ID)[0]
    assert snapshot["run_status"] == "FAILED"
    assert snapshot["result_summary"] == {
        "failed_stage": "DEFAULT_ANALYSIS",
        "error_type": "RuntimeError",
    }
    assert "6222" not in str(snapshot)


def test_enhanced_mode_is_explicitly_blocked_while_feature_is_disabled(tmp_path, monkeypatch):
    _setup_project(tmp_path, monkeypatch)
    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id="person-1",
    )

    preview = analysis_orchestrator.preview(context)
    assert preview["mode_available"] is False
    assert preview["main_subject_profile_complete"] is False
    assert "main_subject_not_found" in preview["missing_profile_fields"]

    try:
        analysis_orchestrator.run(context)
    except ValueError as exc:
        assert "尚未在系统设置中启用" in str(exc)
    else:
        raise AssertionError("未启用的增强模式不得静默降级为默认分析")


def test_preview_uses_existing_person_accounts_and_public_fund_transactions(tmp_path, monkeypatch):
    _setup_project(tmp_path, monkeypatch)
    with get_sqlite_connection() as conn:
        conn.execute(
            """
            INSERT INTO project_people (
                id, project_id, person_name, verification_status, source_type,
                work_unit, job_title, case_role, is_public_official, updated_at
            ) VALUES ('person-1', ?, '测试对象', 'verified', 'manual',
                      '测试市政府', '分管领导', '主要对象', 1, '2026-07-14 01:00:00')
            """,
            (PROJECT_ID,),
        )
        conn.execute(
            """
            INSERT INTO project_accounts (
                id, project_id, account_name, account_number, owner_entity_type,
                owner_entity_id, verification_status
            ) VALUES ('account-1', ?, '测试对象', '6222000000000001', 'person', 'person-1', 'verified')
            """,
            (PROJECT_ID,),
        )
    with get_duckdb_connection() as conn:
        conn.execute(
            """
            INSERT INTO transactions (
                transaction_id, project_id, source_file_id, source_row,
                account_name, account_number, transaction_date, income_amount,
                expense_amount, counterparty_name, transaction_summary,
                extraction_confidence, verification_status
            ) VALUES ('fund-1', ?, 'source-1', 1, '测试对象', '6222000000000001',
                      '2026-01-01', 50000, 0, '测试市财政局', '乡村振兴专项资金', 0.99, 'auto_pass')
            """,
            (PROJECT_ID,),
        )

    context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id="person-1",
    )
    preview = analysis_orchestrator.preview(context)

    assert preview["main_subject_profile_complete"] is True
    assert preview["controlled_accounts_count"] == 1
    assert preview["special_fund_context_available"] is True
    assert preview["special_fund_context_status"] == "INSUFFICIENT_DATA"
    generic = next(item for item in preview["special_fund_programs"] if item["name"] == "专项资金")
    assert generic["suggested_fund_type"] == "OTHER_SPECIAL_FUNDS"
    assert generic["suggested_fund_source"] == ""


def test_existing_risk_run_route_defaults_to_default_analysis(tmp_path, monkeypatch):
    _setup_project(tmp_path, monkeypatch)
    captured = {}

    def fake_run_rules(project_id: str, params: dict | None = None) -> dict:
        captured["params"] = params
        return {"risk_count": 0, "params": params}

    monkeypatch.setattr(risk_service, "run_rules", fake_run_rules)
    body = run_risks(PROJECT_ID, RiskRunRequest())

    assert body["analysis_mode"] == "DEFAULT_ANALYSIS"
    assert body["enhancement_applied"] is False
    assert set(captured["params"]) == set(DEFAULT_RISK_PARAMS)
    assert "analysis_mode" not in captured["params"]
    assert len(analysis_config_service.list_snapshots(PROJECT_ID)) == 1


def test_feature_flags_have_safe_defaults_and_can_be_updated(tmp_path, monkeypatch):
    _setup_project(tmp_path, monkeypatch)
    current = settings_service.get()
    assert current["enable_subject_profile_enhanced_scan"] is False
    assert current["enable_organization_fund_fact_detector"] is False
    assert current["enable_legacy_special_fund_adapter"] is False
    assert current["enable_unified_clue_merge"] is False
    assert current["enable_legacy_special_fund_compatibility_api"] is True

    updated = settings_service.update({"enable_subject_profile_enhanced_scan": True})
    assert updated["enable_subject_profile_enhanced_scan"] is True
    assert updated["enable_enhanced_result_ui"] is True
    assert updated["dependency_adjustments"] == [{
        "setting": "enable_enhanced_result_ui",
        "required_by": "enable_subject_profile_enhanced_scan",
        "reason": "主体增强扫描需要增强结果界面",
    }]

    organization_updated = settings_service.update({
        "enable_enhanced_result_ui": False,
        "enable_subject_profile_enhanced_scan": False,
        "enable_organization_fund_fact_detector": True,
    })
    assert organization_updated["enable_organization_fund_fact_detector"] is True
    assert organization_updated["enable_subject_profile_enhanced_scan"] is True
    assert organization_updated["enable_enhanced_result_ui"] is True


def test_nested_analysis_settings_are_merged_without_losing_other_weights(tmp_path, monkeypatch):
    _setup_project(tmp_path, monkeypatch)

    first = settings_service.update({
        "enhanced_score_weights": {"evidence_warning_threshold": 75.0},
    })
    assert first["enhanced_score_weights"]["evidence_warning_threshold"] == 75.0
    assert first["enhanced_score_weights"]["transaction_quality_warning_threshold"] == 70.0
    assert first["enhanced_score_weights"]["authority"] == 0.10

    second = settings_service.update({
        "enhanced_score_weights": {"max_profile_increment": 25.0},
    })
    assert second["enhanced_score_weights"]["max_profile_increment"] == 25.0
    assert second["enhanced_score_weights"]["evidence_warning_threshold"] == 75.0
    assert second["enhanced_score_weights"]["relationship"] == 0.08


def test_feature_dependencies_prevent_enabled_but_invisible_analysis(tmp_path, monkeypatch):
    _setup_project(tmp_path, monkeypatch)

    updated = settings_service.update({
        "enable_enhanced_result_ui": False,
        "enable_legacy_special_fund_adapter": False,
        "enable_unified_clue_merge": True,
        "enable_special_fund_detail_detectors": True,
    })

    assert updated["enable_unified_clue_merge"] is True
    assert updated["enable_enhanced_result_ui"] is True
    assert updated["enable_special_fund_detail_detectors"] is True
    assert updated["enable_legacy_special_fund_adapter"] is True
    assert {item["setting"] for item in updated["dependency_adjustments"]} == {
        "enable_enhanced_result_ui", "enable_legacy_special_fund_adapter",
    }


def test_historical_risk_rows_receive_safe_unified_result_defaults(tmp_path, monkeypatch):
    _setup_project(tmp_path, monkeypatch)
    risk_service._insert_risk(
        project_id=PROJECT_ID,
        rule_code="TEST_RULE",
        rule_name="测试旧规则",
        risk_level="low",
        confidence=0.5,
        accounts=["6222000000000001"],
        counterparties=[],
        transactions=["tx-1"],
        params={},
        detail={"trigger": "测试"},
    )

    risk = risk_service.list_risks(PROJECT_ID)[0]
    assert risk["analysis_mode"] == "DEFAULT_ANALYSIS"
    assert risk["source_engine"] == "EXISTING_DEFAULT_ENGINE"
    assert risk["source_rule_ids"] == ["TEST_RULE"]
    assert risk["enhancement_applied"] is False
    assert risk["legacy_result_ids"] == []
