from dataclasses import dataclass, field
from enum import Enum


class AnalysisMode(str, Enum):
    DEFAULT_ANALYSIS = "DEFAULT_ANALYSIS"
    SUBJECT_PROFILE_ENHANCED = "SUBJECT_PROFILE_ENHANCED"


class ScenarioScope(str, Enum):
    ALL_APPLICABLE = "ALL_APPLICABLE"
    SPECIAL_FUND_ONLY = "SPECIAL_FUND_ONLY"


@dataclass(frozen=True)
class AnalysisContext:
    project_id: str
    analysis_mode: AnalysisMode = AnalysisMode.DEFAULT_ANALYSIS
    main_subject_id: str | None = None
    scenario_scope: ScenarioScope = ScenarioScope.ALL_APPLICABLE
    enable_special_fund_context: bool = True
    enhancement_options: dict = field(default_factory=dict)
    compatibility_source: str | None = None

