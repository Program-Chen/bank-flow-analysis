import pytest

from app.core.config import settings
from app.db.duckdb import run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.analysis_orchestrator import analysis_orchestrator
from app.services.analysis_config_service import analysis_config_service
from app.services.analysis_refresh_service import analysis_refresh_service


PROJECT_ID = "analysis-refresh-project"


def _setup(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '自动更新测试', 'REFRESH')",
            (PROJECT_ID,),
        )


def test_refresh_tracks_versions_and_clears_previous_error(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    version = analysis_refresh_service.mark_changed(PROJECT_ID, "新流水已入库")
    monkeypatch.setattr(analysis_orchestrator, "run", lambda context, **kwargs: {"risk_count": 7})

    result = analysis_refresh_service.refresh(PROJECT_ID)
    state = analysis_refresh_service.get_state(PROJECT_ID)

    assert result["status"] == "current"
    assert state["data_version"] == version
    assert state["analyzed_version"] == version
    assert state["last_reason"] == "新流水已入库"
    assert state["last_error_code"] is None
    assert state["last_error_message"] is None
    assert state["refresh_started_at"]


def test_refresh_failure_keeps_actionable_safe_state_and_can_be_queued(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    analysis_refresh_service.mark_changed(PROJECT_ID, "流水文件入库：source-sensitive")

    def fail(context, **kwargs):
        raise RuntimeError("银行卡6222000000000001处理失败")

    monkeypatch.setattr(analysis_orchestrator, "run", fail)
    with pytest.raises(RuntimeError):
        analysis_refresh_service.refresh(PROJECT_ID)

    failed = analysis_refresh_service.get_state(PROJECT_ID)
    assert failed["status"] == "failed"
    assert failed["last_error_code"] == "RuntimeError"
    assert "上一版分析结果已保留" in failed["last_error_message"]
    assert "6222000000000001" not in failed["last_error_message"]

    queued = analysis_refresh_service.queue_refresh(PROJECT_ID)
    assert queued["status"] == "queued"
    state = analysis_refresh_service.get_state(PROJECT_ID)
    assert state["last_error_code"] is None
    assert state["last_error_message"] is None


def test_refresh_inherits_latest_completed_analysis_configuration(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    previous_context = analysis_orchestrator.build_context(
        PROJECT_ID,
        analysis_mode="SUBJECT_PROFILE_ENHANCED",
        main_subject_id="person-1",
        scenario_scope="SPECIAL_FUND_ONLY",
        enable_special_fund_context=False,
        enhancement_options={"graph_depth": 4, "include_related_persons": True},
    )
    previous = analysis_config_service.create_snapshot(
        previous_context,
        risk_params={"large_amount_threshold": 123456},
        feature_flags={"enable_subject_profile_enhanced_scan": True},
        config_versions={"scenario_registry": "test"},
    )
    analysis_config_service.complete_snapshot(
        PROJECT_ID, previous["id"], result_summary={"risk_count": 1}, durations={},
    )
    analysis_refresh_service.mark_changed(PROJECT_ID, "新流水已入库")
    captured = {}

    def capture(context, **kwargs):
        captured["context"] = context
        captured["risk_params"] = kwargs.get("risk_params")
        return {"risk_count": 9, "analysis_mode": context.analysis_mode.value}

    monkeypatch.setattr(analysis_orchestrator, "run", capture)
    result = analysis_refresh_service.refresh(PROJECT_ID)

    inherited = captured["context"]
    assert inherited.analysis_mode.value == "SUBJECT_PROFILE_ENHANCED"
    assert inherited.main_subject_id == "person-1"
    assert inherited.scenario_scope.value == "SPECIAL_FUND_ONLY"
    assert inherited.enable_special_fund_context is False
    assert inherited.enhancement_options == {"graph_depth": 4, "include_related_persons": True}
    assert inherited.compatibility_source == "AUTO_REFRESH_ANALYSIS"
    assert captured["risk_params"] == {"large_amount_threshold": 123456}
    assert result["inherited_snapshot_id"] == previous["id"]


def test_refresh_catches_up_when_data_changes_during_analysis(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    first_version = analysis_refresh_service.mark_changed(PROJECT_ID, "第一批资料变更")
    calls = []

    def change_during_first_run(context, **kwargs):
        calls.append(context)
        if len(calls) == 1:
            analysis_refresh_service.mark_changed(PROJECT_ID, "分析期间又有资料变更")
        return {"risk_count": len(calls)}

    monkeypatch.setattr(analysis_orchestrator, "run", change_during_first_run)
    result = analysis_refresh_service.refresh(PROJECT_ID)
    state = analysis_refresh_service.get_state(PROJECT_ID)

    assert first_version == 1
    assert len(calls) == 2
    assert result["refresh_cycles"] == 2
    assert result["status"] == "current"
    assert result["data_version"] == 2
    assert state["data_version"] == 2
    assert state["analyzed_version"] == 2
    assert state["status"] == "current"
    assert state["last_reason"] == "分析期间又有资料变更"
