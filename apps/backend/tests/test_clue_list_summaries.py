from app.services.clue_merge_service import ClueMergeService
from app.services.legacy_special_fund_adapter import LegacySpecialFundAdapter
from app.services.risk_service import RiskService
from app.services.unified_result_service import UnifiedResultService


def test_risk_summary_keeps_list_fields_without_full_evidence():
    summary = RiskService._risk_summary({
        "id": "risk-1",
        "project_id": "project-1",
        "rule_code": "RULE",
        "rule_name": "测试规则",
        "involved_accounts": ["account-1"],
        "involved_transactions": ["tx-1", "tx-2"],
        "rule_params": {"large": "value"},
        "calculation_detail": {"trigger": "需要核查", "raw_rows": list(range(100))},
    })

    assert summary["involved_transaction_count"] == 2
    assert summary["involved_transactions"] == []
    assert summary["rule_params"] == {}
    assert summary["calculation_detail"] == {"trigger": "需要核查"}


def test_special_fund_summary_drops_raw_legacy_payload():
    summary = LegacySpecialFundAdapter._anomaly_summary({
        "id": "anomaly-1",
        "involved_transactions": ["tx-1"],
        "raw_legacy_result": {"rows": list(range(100))},
        "supporting_facts": [{"fact": "full evidence"}],
    })

    assert summary["involved_transaction_count"] == 1
    assert summary["involved_transactions"] == []
    assert "raw_legacy_result" not in summary
    assert "supporting_facts" not in summary


def test_enhanced_summary_exposes_counts_instead_of_paths():
    summary = ClueMergeService._clue_summary({
        "id": "clue-1",
        "transactions": ["tx-1", "tx-2"],
        "fund_paths": [{"transaction_ids": ["tx-1"]}],
        "enhancement_reasons": ["一", "二", "三", "四"],
    })

    assert summary["transaction_count"] == 2
    assert summary["fund_path_count"] == 1
    assert summary["transactions"] == []
    assert summary["fund_paths"] == []
    assert summary["enhancement_reasons"] == ["一", "二", "三"]


def test_unified_summary_keeps_source_identity_only():
    summary = UnifiedResultService._group_summary({
        "id": "unified-1",
        "transactions": ["tx-1", "tx-2"],
        "accounts": ["account-1"],
        "why": ["原因一", "原因二", "原因三", "原因四"],
        "sources": [{
            "source_type": "default",
            "id": "risk-1",
            "transactions": ["tx-1", "tx-2"],
            "missing_elements": ["完整详情"],
        }],
    })

    assert summary["transaction_count"] == 2
    assert summary["account_count"] == 1
    assert summary["transactions"] == []
    assert summary["accounts"] == []
    assert summary["sources"] == [{"source_type": "default", "id": "risk-1"}]
    assert summary["why"] == ["原因一", "原因二", "原因三"]
