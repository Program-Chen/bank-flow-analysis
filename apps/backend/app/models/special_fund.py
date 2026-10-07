from dataclasses import dataclass, field

from app.models.analysis import AnalysisContext


@dataclass(frozen=True)
class LegacySpecialFundInput:
    analysis_context: AnalysisContext
    legacy_rows: list[dict]
    linked_rules_by_account: dict[str, list[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class LegacySpecialFundResult:
    project_id: str
    analysis_config_snapshot_id: str | None
    legacy_result_id: str
    legacy_rule_id: str
    legacy_rule_name: str
    risk_level: str
    confidence: float
    involved_accounts: list[str]
    involved_counterparties: list[str]
    involved_transactions: list[str]
    legacy_thresholds: dict
    calculation_detail: dict
    linked_default_rule_ids: list[str]


@dataclass(frozen=True)
class SpecialFundAnomaly:
    id: str
    project_id: str
    analysis_config_snapshot_id: str | None
    legacy_result_id: str
    legacy_rule_id: str
    legacy_rule_name: str
    legacy_algorithm_version: str
    scenario_id: str
    anomaly_type: str
    title: str
    description: str
    risk_level: str
    confidence: float
    total_amount: float
    transaction_count: int
    involved_accounts: list[str]
    involved_counterparties: list[str]
    involved_transactions: list[str]
    linked_default_rule_ids: list[str]
    legacy_thresholds: dict
    supporting_facts: list[dict]
    raw_legacy_result: dict
    context_status: str = "INSUFFICIENT_DATA"
    result_origin: str = "LEGACY_ADAPTER"
    source_engine: str = "LEGACY_SPECIAL_FUND_ENGINE"
    review_status: str = "pending"
    review_conclusion: str | None = None
    special_fund_program_id: str | None = None
    special_fund_program_name: str | None = None
    fund_context_confidence: float = 0.0
    fund_context_reasons: list[str] = field(default_factory=list)
