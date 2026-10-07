from pydantic import BaseModel, Field

from app.models.analysis import AnalysisMode, ScenarioScope


class EnhancementOptionsPayload(BaseModel):
    graph_depth: int | None = Field(default=None, ge=1, le=5)
    trace_window_days: int | None = Field(default=None, ge=1, le=90)
    include_related_persons: bool = True
    include_controlled_companies: bool = True


class AnalysisOptionsPayload(BaseModel):
    analysis_mode: AnalysisMode = AnalysisMode.DEFAULT_ANALYSIS
    main_subject_id: str | None = None
    scenario_scope: ScenarioScope = ScenarioScope.ALL_APPLICABLE
    enable_special_fund_context: bool = True
    enhancement_options: EnhancementOptionsPayload | None = None


class AnalysisPreviewRequest(AnalysisOptionsPayload):
    pass
