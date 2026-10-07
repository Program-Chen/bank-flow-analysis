from app.models.analysis import AnalysisContext, AnalysisMode
from app.services.legacy_special_fund_adapter import legacy_special_fund_adapter
from app.services.profile_funding_fact_service import profile_funding_fact_service


def test_profile_funding_facts_preserve_legacy_adapter_payload(monkeypatch):
    source = {
        "id": "fact-1",
        "result_origin": "LEGACY_ADAPTER",
        "legacy_rule_id": "PUBLIC_COLLECTIVE_FUND_ATTENTION",
        "involved_transactions": ["tx-1", "tx-2"],
        "special_fund_program_id": "program-1",
    }
    monkeypatch.setattr(
        legacy_special_fund_adapter,
        "list_anomalies",
        lambda project_id, snapshot_id: [source, {**source, "id": "historical", "result_origin": "HISTORICAL_LEGACY"}],
    )
    context = AnalysisContext(
        project_id="project-1",
        analysis_mode=AnalysisMode.SUBJECT_PROFILE_ENHANCED,
        main_subject_id="person-1",
    )

    facts = profile_funding_fact_service.list_facts(context, "snapshot-1")

    assert len(facts) == 1
    assert facts[0]["id"] == "fact-1"
    assert facts[0]["legacy_rule_id"] == source["legacy_rule_id"]
    assert facts[0]["involved_transactions"] == source["involved_transactions"]
    assert facts[0]["special_fund_program_id"] == source["special_fund_program_id"]
    assert facts[0]["fact_source_kind"] == "SPECIAL_FUND_ANOMALY"
    assert facts[0]["applicable_scenario_ids"] == []
    assert "fact_source_kind" not in source
    assert profile_funding_fact_service.source_counts(facts) == {"SPECIAL_FUND_ANOMALY": 1}
