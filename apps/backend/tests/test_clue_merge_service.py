from dataclasses import replace

from app.core.config import settings
from app.db.duckdb import run_duckdb_migrations
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.models.enhanced_analysis import EnhancedClue
from app.models.analysis import AnalysisContext
from app.services.analysis_config_service import analysis_config_service
from app.services.clue_merge_service import clue_merge_service


PROJECT_ID = "clue-merge-project"
SNAPSHOT_ID = "snapshot-merge"
SUBJECT_ID = "person-merge"


def _clue() -> EnhancedClue:
    return EnhancedClue(
        id="clue-a", clue_fingerprint="same-fingerprint", project_id=PROJECT_ID,
        analysis_config_snapshot_id=SNAPSHOT_ID, main_subject_id=SUBJECT_ID,
        subject_profile_id="profile-1", subject_profile_version=1,
        scenario_id="SPECIAL_FUND_RETURN", title="专项资金回流", output_label="专项资金回流核查线索",
        priority_score=72, existing_base_score=55, enhanced_score=17,
        source_engines=["LEGACY_SPECIAL_FUND_ENGINE"], source_rule_ids=["RULE-A"],
        legacy_result_ids=["legacy-a"], enhancement_reasons=["命中职权关联"],
        authority_context=[{"authority_tag": "SPECIAL_FUND_APPROVAL"}],
        fund_nature_context={"anomaly_id": "anomaly-a"}, duty_event_context=[],
        scores={"flow_anomaly_score": 70, "relationship_score": 60},
        transactions=["tx-1"], fund_paths=[{"path_id": "path-a"}],
        related_entities=[{"person_id": "related-1"}], related_events=[],
        supporting_facts=[{"fact": "支持依据A"}], counterevidence=[],
        missing_elements=["缺少合同"], normal_explanations=[],
    )


def test_duplicate_clues_keep_all_sources_and_evidence_without_adding_scores(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '线索合并测试', 'MERGE')",
            (PROJECT_ID,),
        )
    first = _clue()
    second = replace(
        first,
        id="clue-b",
        priority_score=81,
        existing_base_score=60,
        enhanced_score=21,
        source_engines=["PROFILE_ENHANCED_ENGINE", "GRAPH_ENGINE"],
        source_rule_ids=["RULE-B"],
        legacy_result_ids=["legacy-b"],
        enhancement_reasons=["命中关系人账户"],
        scores={"flow_anomaly_score": 65, "relationship_score": 95},
        fund_paths=[{"path_id": "path-b"}],
        supporting_facts=[{"fact": "支持依据B"}],
        counterevidence=[{"fact": "存在正常合同"}],
    )

    saved = clue_merge_service.save([first, second], PROJECT_ID, SNAPSHOT_ID, SUBJECT_ID)

    assert len(saved) == 1
    merged = saved[0]
    assert merged.priority_score == 81
    assert merged.existing_base_score == 60
    assert merged.enhanced_score == 21
    assert merged.scores["flow_anomaly_score"] == 70
    assert merged.scores["relationship_score"] == 95
    assert merged.source_engines == ["LEGACY_SPECIAL_FUND_ENGINE", "PROFILE_ENHANCED_ENGINE", "GRAPH_ENGINE"]
    assert merged.source_rule_ids == ["RULE-A", "RULE-B"]
    assert merged.legacy_result_ids == ["legacy-a", "legacy-b"]
    assert len(merged.fund_paths) == 2
    assert len(merged.supporting_facts) == 2
    assert merged.counterevidence == [{"fact": "存在正常合同"}]
    persisted = clue_merge_service.list(PROJECT_ID, SNAPSHOT_ID)
    assert len(persisted) == 1
    assert persisted[0]["source_rule_ids"] == ["RULE-A", "RULE-B"]
    with get_sqlite_connection() as conn:
        log = conn.execute(
            "SELECT action_type FROM operation_logs WHERE project_id = ? AND action_type = 'CLUE_MERGED'",
            (PROJECT_ID,),
        ).fetchone()
    assert log is not None


def test_daily_list_uses_latest_snapshot_but_history_remains_reviewable(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '线索快照测试', 'SNAPSHOT')",
            (PROJECT_ID,),
        )
    old = replace(_clue(), id="old-clue", analysis_config_snapshot_id="snapshot-a")
    latest = replace(_clue(), id="latest-clue", analysis_config_snapshot_id="snapshot-z", priority_score=88)
    clue_merge_service.save([old], PROJECT_ID, "snapshot-a", SUBJECT_ID)
    clue_merge_service.save([latest], PROJECT_ID, "snapshot-z", SUBJECT_ID)

    assert [item["id"] for item in clue_merge_service.list(PROJECT_ID)] == ["latest-clue"]
    assert [item["id"] for item in clue_merge_service.list(PROJECT_ID, "snapshot-a")] == ["old-clue"]
    reviewed = clue_merge_service.review(PROJECT_ID, "old-clue", "explained", "历史线索说明")
    assert reviewed["id"] == "old-clue"
    assert reviewed["review_status"] == "explained"
    assert reviewed["original_priority_score"] == old.priority_score
    assert reviewed["adjusted_priority_score"] == old.priority_score - 15
    assert reviewed["manual_counterevidence_penalty"] == 15
    assert reviewed["manual_counterevidence"][0]["description"] == "历史线索说明"
    assert reviewed["counterevidence"][-1]["fact_type"] == "MANUAL_NORMAL_EXPLANATION"

    inherited_clue = replace(_clue(), id="inherited-clue", analysis_config_snapshot_id="snapshot-next")
    clue_merge_service.save([inherited_clue], PROJECT_ID, "snapshot-next", SUBJECT_ID)
    inherited = clue_merge_service.list(PROJECT_ID, "snapshot-next")[0]
    assert inherited["review_status"] == "explained"
    assert inherited["review_conclusion"] == "历史线索说明"
    assert inherited["adjusted_priority_score"] == inherited["priority_score"] - 15

    with get_sqlite_connection() as conn:
        counterevidence_log = conn.execute(
            "SELECT 1 FROM operation_logs WHERE project_id = ? AND target_id = ? AND action_type = 'COUNTEREVIDENCE_ADDED'",
            (PROJECT_ID, "old-clue"),
        ).fetchone()
    assert counterevidence_log is not None

    changed_clue = replace(
        _clue(), id="changed-clue", clue_fingerprint="changed-fingerprint",
        analysis_config_snapshot_id="snapshot-changed", transactions=["tx-1", "tx-new"],
    )
    clue_merge_service.save([changed_clue], PROJECT_ID, "snapshot-changed", SUBJECT_ID)
    changed = clue_merge_service.list(PROJECT_ID, "snapshot-changed")[0]
    assert changed["review_status"] == "pending"
    assert changed["review_conclusion"] is None


def test_latest_completed_zero_result_snapshot_does_not_show_previous_enhanced_clues(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    run_duckdb_migrations()
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, '增强零结果测试', 'ZERO-CLUE')",
            (PROJECT_ID,),
        )
    historical = replace(_clue(), id="historical-clue", analysis_config_snapshot_id="historical-snapshot")
    clue_merge_service.save([historical], PROJECT_ID, "historical-snapshot", SUBJECT_ID)

    context = AnalysisContext(project_id=PROJECT_ID)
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

    assert clue_merge_service.list(PROJECT_ID) == []
    assert [item["id"] for item in clue_merge_service.list(PROJECT_ID, "historical-snapshot")] == ["historical-clue"]


def test_deserialize_normalizes_valid_json_with_wrong_historical_types():
    item = clue_merge_service._deserialize({
        "source_rule_ids_json": '"RULE-A"',
        "transactions_json": '{"transaction_id": "tx-1"}',
        "supporting_facts_json": "12",
        "counterevidence_json": "null",
        "fund_nature_context_json": "[]",
        "normal_explanations_json": "not-json",
    })

    assert item["source_rule_ids"] == ["RULE-A"]
    assert item["transactions"] == [{"transaction_id": "tx-1"}]
    assert item["supporting_facts"] == [12]
    assert item["counterevidence"] == []
    assert item["fund_nature_context"] == {}
    assert item["normal_explanations"] == []


def test_merge_tolerates_scalar_lists_and_invalid_historical_scores():
    first = replace(
        _clue(),
        source_engines="LEGACY_SPECIAL_FUND_ENGINE",
        source_rule_ids=None,
        priority_score="invalid",
        existing_base_score=None,
        scores={"flow_anomaly_score": "invalid"},
    )
    second = replace(
        _clue(),
        id="clue-dirty-right",
        source_engines=["PROFILE_ENHANCED_ENGINE"],
        source_rule_ids="RULE-B",
        priority_score="81",
        existing_base_score="60",
        enhanced_score="21",
        scores={"flow_anomaly_score": "70", "network_score": None},
    )

    merged = clue_merge_service._merge(first, second)

    assert merged.priority_score == 81
    assert merged.existing_base_score == 60
    assert merged.enhanced_score == 21
    assert merged.source_engines == ["LEGACY_SPECIAL_FUND_ENGINE", "PROFILE_ENHANCED_ENGINE"]
    assert merged.source_rule_ids == ["RULE-B"]
    assert merged.scores == {"flow_anomaly_score": 70, "network_score": 0}
