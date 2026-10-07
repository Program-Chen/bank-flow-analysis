from app.api.analysis import unified_clues
from app.services.project_service import project_service
from app.services.settings_service import settings_service
from app.services.unified_result_service import UnifiedResultService, unified_result_service
from app.services.analysis_config_service import analysis_config_service
from app.services.risk_service import risk_service
from app.services.legacy_special_fund_adapter import legacy_special_fund_adapter
from app.services.clue_merge_service import clue_merge_service


def _risk(**overrides):
    item = {
        "id": "risk-1", "rule_code": "PUBLIC_COLLECTIVE_FUND_ATTENTION",
        "rule_name": "专项或集体资金待核对", "risk_level": "medium", "confidence": 0.8,
        "involved_accounts": ["account-a"], "involved_counterparties": ["财政局"],
        "involved_transactions": ["tx-1", "tx-2"], "calculation_detail": {"trigger": "专项资金入账"},
        "review_status": "reviewed", "review_conclusion": "已初步核对",
    }
    item.update(overrides)
    return item


def _special(**overrides):
    item = {
        "id": "special-1", "legacy_result_id": "risk-1", "legacy_rule_id": "PUBLIC_COLLECTIVE_FUND_ATTENTION",
        "title": "专项资金流转事实", "risk_level": "medium", "confidence": 0.84,
        "involved_accounts": ["account-a"], "involved_counterparties": ["财政局"],
        "involved_transactions": ["tx-1", "tx-2"], "linked_default_rule_ids": ["PUBLIC_COLLECTIVE_FUND_ATTENTION"],
        "description": "识别到专项资金进入该账户", "source_engine": "LEGACY_SPECIAL_FUND_ENGINE",
        "review_status": "explained", "review_conclusion": "用途待核对", "analysis_config_snapshot_id": "snapshot-1",
    }
    item.update(overrides)
    return item


def _enhanced(**overrides):
    item = {
        "id": "enhanced-1", "output_label": "专项资金与主体职权关联线索", "priority_score": 91,
        "legal_applicability_confidence": 82, "transactions": ["tx-1", "tx-2", "tx-3"],
        "source_rule_ids": ["PUBLIC_COLLECTIVE_FUND_ATTENTION"], "legacy_result_ids": ["special-1"],
        "source_engines": ["PROFILE_ENHANCED_ENGINE", "GRAPH_ENGINE"],
        "enhancement_reasons": ["专项资金、职权和关系路径共同命中"],
        "data_quality_score": 92, "evidence_completeness_score": 88, "missing_elements": [],
        "review_status": "pending", "review_conclusion": None, "analysis_config_snapshot_id": "snapshot-1",
    }
    item.update(overrides)
    return item


def test_cross_engine_results_are_projected_as_one_clue_without_adding_scores():
    service = UnifiedResultService()

    result = service.project([_risk()], [_special()], [_enhanced()])

    assert len(result) == 1
    clue = result[0]
    assert clue["source_count"] == 3
    assert clue["priority_score"] == 91
    assert clue["review_status"] == "pending"
    assert set(clue["transactions"]) == {"tx-1", "tx-2", "tx-3"}
    assert set(clue["source_engines"]) == {
        "EXISTING_DEFAULT_ENGINE", "LEGACY_SPECIAL_FUND_ENGINE", "PROFILE_ENHANCED_ENGINE", "GRAPH_ENGINE",
    }
    assert {item["source_type"] for item in clue["sources"]} == {"default", "special_fund", "enhanced"}
    default_source = next(item for item in clue["sources"] if item["source_type"] == "default")
    assert default_source["rule_code"] == "PUBLIC_COLLECTIVE_FUND_ATTENTION"
    assert default_source["transactions"] == ["tx-1", "tx-2"]
    assert default_source["why"] == ["专项资金入账"]
    assert clue["quality_limited"] is False
    assert clue["data_quality_score"] == 92
    assert clue["evidence_completeness_score"] == 88


def test_unified_view_keeps_low_quality_warnings_from_enhanced_source():
    service = UnifiedResultService()
    result = service.project([_risk()], [_special()], [_enhanced(
        data_quality_score=45,
        evidence_completeness_score=35,
        missing_elements=[
            "原始流水质量不足（45分），当前结果只能作为待核线索，需先核对原始文件和关键字段",
            "材料覆盖不足（35分），当前结果不能作为确定性结论，需先补齐关键依据",
        ],
    )])

    assert len(result) == 1
    clue = result[0]
    assert clue["quality_limited"] is True
    assert clue["data_quality_score"] == 45
    assert clue["evidence_completeness_score"] == 35
    assert len(clue["quality_warnings"]) == 2
    enhanced = next(item for item in clue["sources"] if item["source_type"] == "enhanced")
    assert enhanced["quality_warnings"] == clue["quality_warnings"]
    assert len(enhanced["missing_elements"]) == 2


def test_unrelated_evidence_is_not_merged_and_mixed_review_is_visible():
    service = UnifiedResultService()
    unrelated = _special(
        id="special-unrelated", legacy_result_id="another-risk", linked_default_rule_ids=[],
        involved_accounts=["account-b"], involved_transactions=["tx-9"], review_status="excluded",
    )

    result = service.project([_risk()], [unrelated], [])

    assert len(result) == 2
    assert {item["source_count"] for item in result} == {1}
    assert {item["review_status"] for item in result} == {"confirmed", "excluded"}


def test_group_with_different_completed_outcomes_is_marked_partially_reviewed():
    service = UnifiedResultService()

    result = service.project([_risk()], [_special()], [])

    assert len(result) == 1
    assert result[0]["review_status"] == "partially_reviewed"


def test_enhanced_confidence_accepts_fraction_and_percentage_scales():
    service = UnifiedResultService()

    fraction = service.project([], [], [_enhanced(id="fraction", legal_applicability_confidence=0.82)])[0]
    percentage = service.project([], [], [_enhanced(id="percentage", legal_applicability_confidence=82)])[0]

    assert fraction["confidence"] == 0.82
    assert percentage["confidence"] == 0.82


def test_manual_normal_explanation_lowers_view_priority_but_keeps_original_score():
    service = UnifiedResultService()

    enhanced = service.project([], [], [
        _enhanced(review_status="explained", review_conclusion="已有真实合同和验收材料")
    ])[0]
    special = service.project([], [
        _special(review_status="explained", review_conclusion="属于政策允许的结余退款")
    ], [])[0]

    assert enhanced["original_priority_score"] == 91
    assert enhanced["priority_score"] == 76
    assert enhanced["manual_counterevidence_penalty"] == 15
    assert enhanced["manual_counterevidence"][0]["description"] == "已有真实合同和验收材料"
    assert special["original_priority_score"] == 84
    assert special["priority_score"] == 69
    assert special["sources"][0]["manual_counterevidence"][0]["description"] == "属于政策允许的结余退款"


def test_empty_projection_is_empty():
    service = UnifiedResultService()

    assert service.project([], [], []) == []
    assert service.project(None, None, None) == []


def test_projection_loads_manual_penalty_once_for_all_explained_sources(monkeypatch):
    from app.services.manual_counterevidence_service import manual_counterevidence_service

    calls = []
    monkeypatch.setattr(manual_counterevidence_service, "configured_penalty", lambda: calls.append(1) or 15)
    results = UnifiedResultService().project([], [
        _special(id=f"special-{index}", legacy_result_id=None, involved_transactions=[f"tx-{index}"])
        for index in range(20)
    ], [])
    assert len(calls) == 1
    assert len(results) == 20
    assert all(result["priority_score"] == 69 for result in results)


def test_dirty_historical_scalar_fields_are_kept_whole_and_invalid_scores_fall_back_to_zero():
    service = UnifiedResultService()
    risk = _risk(
        id="dirty-risk", confidence="unknown", involved_accounts="account-whole",
        involved_counterparties="counterparty-whole", involved_transactions=None,
        calculation_detail="old unstructured text",
    )
    enhanced = _enhanced(
        id="dirty-enhanced", priority_score="invalid", legal_applicability_confidence="invalid",
        transactions="tx-whole", source_rule_ids="RULE-WHOLE", legacy_result_ids=None,
        source_engines="PROFILE_ENHANCED_ENGINE", enhancement_reasons="完整说明",
    )

    result = service.project([risk], [], [enhanced])

    assert len(result) == 2
    default = next(item for item in result if item["primary_source_type"] == "default")
    profile = next(item for item in result if item["primary_source_type"] == "enhanced")
    assert default["accounts"] == ["account-whole"]
    assert default["counterparties"] == ["counterparty-whole"]
    assert default["priority_score"] == 0
    assert profile["transactions"] == ["tx-whole"]
    assert profile["source_engines"] == ["PROFILE_ENHANCED_ENGINE"]
    assert profile["why"] == ["完整说明"]
    assert profile["confidence"] == 0


def test_missing_legacy_result_id_does_not_merge_on_null_marker():
    service = UnifiedResultService()
    special = _special(
        id="special-without-legacy-id", legacy_result_id=None, linked_default_rule_ids=[],
        involved_transactions=["special-tx"], involved_accounts=["special-account"],
    )
    enhanced = _enhanced(
        id="enhanced-with-null-marker", legacy_result_ids=[None], source_rule_ids=[],
        transactions=["enhanced-tx"],
    )

    result = service.project([], [special], [enhanced])

    assert len(result) == 2
    assert {item["source_count"] for item in result} == {1}


def test_strict_evidence_fallback_merges_cross_engine_results_only_with_shared_account():
    service = UnifiedResultService()
    risk = _risk(
        id="fallback-risk", rule_code="UNLINKED-RULE",
        involved_transactions=["tx-1", "tx-2", "tx-3", "tx-4", "tx-5"],
        involved_accounts=["shared-account"],
    )
    matching = _special(
        id="fallback-special", legacy_result_id=None, linked_default_rule_ids=[],
        involved_transactions=["tx-1", "tx-2", "tx-3", "tx-4", "tx-6"],
        involved_accounts=["shared-account"],
    )
    different_account = _special(
        id="different-account", legacy_result_id=None, linked_default_rule_ids=[],
        involved_transactions=["tx-1", "tx-2", "tx-3", "tx-4", "tx-7"],
        involved_accounts=["another-account"],
    )

    result = service.project([risk], [matching, different_account], [])

    assert len(result) == 2
    assert sorted(item["source_count"] for item in result) == [1, 2]


def test_same_engine_results_remain_independent_and_nested_dirty_identifiers_are_safe():
    service = UnifiedResultService()
    first = _risk(id="same-engine-1", involved_transactions=[{"old_id": 1}])
    second = _risk(id="same-engine-2", involved_transactions=[{"old_id": 1}])

    result = service.project([first, second, "broken historical row"], [], [])

    assert len(result) == 2
    assert all(item["source_count"] == 1 for item in result)
    assert all(item["transactions"] == ['{"old_id": 1}'] for item in result)


def test_candidate_blocking_skips_disconnected_results_and_keeps_explicit_links():
    service = UnifiedResultService()
    disconnected = [
        service._risk_source(_risk(id=f"risk-{index}", involved_transactions=[f"risk-tx-{index}"]))
        for index in range(50)
    ] + [
        service._special_fund_source(_special(
            id=f"special-{index}", legacy_result_id=None, linked_default_rule_ids=[],
            involved_transactions=[f"special-tx-{index}"],
        ))
        for index in range(50)
    ]

    assert service._candidate_pairs(disconnected) == []

    linked = [
        service._risk_source(_risk(id="linked-risk", involved_transactions=[])),
        service._special_fund_source(_special(
            id="linked-special", legacy_result_id="linked-risk", linked_default_rule_ids=[],
            involved_transactions=[],
        )),
        service._enhanced_source(_enhanced(
            id="linked-enhanced", legacy_result_ids=["linked-special"], source_rule_ids=[],
            transactions=[],
        )),
    ]
    assert service._candidate_pairs(linked) == [(0, 1), (1, 2)]


def test_candidate_blocking_matches_brute_force_projection_for_representative_sources():
    service = UnifiedResultService()
    risks = [
        _risk(id="r1"),
        _risk(id="r2", rule_code="OTHER", involved_accounts=["account-b"], involved_transactions=["tx-7", "tx-8"]),
    ]
    specials = [
        _special(id="s1"),
        _special(
            id="s2", legacy_result_id=None, linked_default_rule_ids=[],
            involved_accounts=["account-b"], involved_transactions=["tx-7", "tx-8"],
        ),
    ]
    enhanced = [_enhanced(id="e1")]
    sources = [
        *[service._risk_source(item) for item in risks],
        *[service._special_fund_source(item) for item in specials],
        *[service._enhanced_source(item) for item in enhanced],
    ]
    brute_force_matches = {
        (left, right)
        for left in range(len(sources))
        for right in range(left + 1, len(sources))
        if service._same_fact(sources[left], sources[right])
    }

    blocked_matches = {
        pair for pair in service._candidate_pairs(sources)
        if service._same_fact(sources[pair[0]], sources[pair[1]])
    }

    assert blocked_matches == brute_force_matches


def test_numeric_historical_result_ids_still_form_explicit_links():
    service = UnifiedResultService()

    result = service.project(
        [_risk(id=101, involved_transactions=[])],
        [_special(id=202, legacy_result_id=101, linked_default_rule_ids=[], involved_transactions=[])],
        [_enhanced(id=303, legacy_result_ids=[202], source_rule_ids=[], transactions=[])],
    )

    assert len(result) == 1
    assert result[0]["source_count"] == 3
    assert {source["id"] for source in result[0]["sources"]} == {"101", "202", "303"}


def test_unified_list_pins_special_and_enhanced_sources_to_one_completed_snapshot(monkeypatch):
    calls = []
    monkeypatch.setattr(analysis_config_service, "latest_completed_snapshot_id", lambda project_id: "snapshot-fixed")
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

    assert UnifiedResultService().list("project-1") == []
    assert calls == [("special", "snapshot-fixed"), ("enhanced", "snapshot-fixed")]


def test_unified_clues_route_does_not_call_service_when_feature_is_disabled(monkeypatch):
    monkeypatch.setattr(project_service, "get_project", lambda project_id: {"id": project_id})
    monkeypatch.setattr(settings_service, "get", lambda: {"enable_unified_clue_merge": False})
    called = False

    def fail_if_called(project_id: str):
        nonlocal called
        called = True
        raise AssertionError("feature disabled must not run unified projection")

    monkeypatch.setattr(unified_result_service, "list", fail_if_called)

    assert unified_clues("project-1") == []
    assert called is False


def test_unified_clues_route_returns_projection_when_feature_is_enabled(monkeypatch):
    expected = [{"id": "unified-1", "review_status": "pending", "sources": []}]
    monkeypatch.setattr(project_service, "get_project", lambda project_id: {"id": project_id})
    monkeypatch.setattr(settings_service, "get", lambda: {"enable_unified_clue_merge": True})
    monkeypatch.setattr(unified_result_service, "list", lambda project_id: expected if project_id == "project-1" else [])

    assert unified_clues("project-1") == expected
