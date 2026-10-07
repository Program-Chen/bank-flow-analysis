from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.schemas.analysis import AnalysisOptionsPayload
from app.services.analysis_orchestrator import analysis_orchestrator
from app.services.project_service import project_service
from app.services.risk_service import DEFAULT_RISK_PARAMS, risk_service

router = APIRouter(prefix="/projects/{project_id}/risks", tags=["risks"])

class RiskReviewUpdate(BaseModel):
    status: str
    conclusion: str | None = None


class RiskRunRequest(AnalysisOptionsPayload):
    quick_in_out_min_amount: float = DEFAULT_RISK_PARAMS["quick_in_out_min_amount"]
    quick_in_out_window_days: int = DEFAULT_RISK_PARAMS["quick_in_out_window_days"]
    quick_in_out_out_ratio: float = DEFAULT_RISK_PARAMS["quick_in_out_out_ratio"]
    supporting_transfer_min_amount: float = DEFAULT_RISK_PARAMS["supporting_transfer_min_amount"]
    scatter_min_in_count: int = DEFAULT_RISK_PARAMS["scatter_min_in_count"]
    scatter_total_income: float = DEFAULT_RISK_PARAMS["scatter_total_income"]
    scatter_window_days: int = DEFAULT_RISK_PARAMS["scatter_window_days"]
    scatter_out_ratio: float = DEFAULT_RISK_PARAMS["scatter_out_ratio"]
    integer_min_amount: float = DEFAULT_RISK_PARAMS["integer_min_amount"]
    integer_min_count: int = DEFAULT_RISK_PARAMS["integer_min_count"]
    periodic_min_count: int = DEFAULT_RISK_PARAMS["periodic_min_count"]
    periodic_tolerance: float = DEFAULT_RISK_PARAMS["periodic_tolerance"]
    periodic_min_amount: float = DEFAULT_RISK_PARAMS["periodic_min_amount"]
    dormant_days: int = DEFAULT_RISK_PARAMS["dormant_days"]
    sudden_active_min_count: int = DEFAULT_RISK_PARAMS["sudden_active_min_count"]
    sudden_active_min_total: float = DEFAULT_RISK_PARAMS["sudden_active_min_total"]
    split_threshold: float = DEFAULT_RISK_PARAMS["split_threshold"]
    split_min_count: int = DEFAULT_RISK_PARAMS["split_min_count"]
    zero_balance_threshold: float = DEFAULT_RISK_PARAMS["zero_balance_threshold"]
    zero_balance_min_expense: float = DEFAULT_RISK_PARAMS["zero_balance_min_expense"]
    batch_counterparty_min_count: int = DEFAULT_RISK_PARAMS["batch_counterparty_min_count"]
    batch_total_amount: float = DEFAULT_RISK_PARAMS["batch_total_amount"]
    same_day_cash_min_amount: float = DEFAULT_RISK_PARAMS["same_day_cash_min_amount"]
    robust_z_threshold: float = DEFAULT_RISK_PARAMS["robust_z_threshold"]
    robust_min_amount: float = DEFAULT_RISK_PARAMS["robust_min_amount"]
    fan_counterparty_min_count: int = DEFAULT_RISK_PARAMS["fan_counterparty_min_count"]
    fan_window_days: int = DEFAULT_RISK_PARAMS["fan_window_days"]
    fan_total_amount: float = DEFAULT_RISK_PARAMS["fan_total_amount"]
    return_flow_min_amount: float = DEFAULT_RISK_PARAMS["return_flow_min_amount"]
    return_flow_window_days: int = DEFAULT_RISK_PARAMS["return_flow_window_days"]
    return_flow_ratio: float = DEFAULT_RISK_PARAMS["return_flow_ratio"]


@router.get("")
def list_risks(project_id: str, summary: bool = False) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return (
        risk_service.list_risks(project_id, summary=True)
        if summary
        else risk_service.list_risks(project_id)
    )

@router.patch("/{risk_id}")
def update_risk_review(project_id: str, risk_id: str, payload: RiskReviewUpdate) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = risk_service.update_review(project_id, risk_id, payload.status, payload.conclusion)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="风险线索不存在")
    return result


@router.post("/run")
def run_risks(project_id: str, payload: RiskRunRequest) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    context = analysis_orchestrator.build_context(
        project_id,
        analysis_mode=payload.analysis_mode,
        main_subject_id=payload.main_subject_id,
        scenario_scope=payload.scenario_scope,
        enable_special_fund_context=payload.enable_special_fund_context,
        enhancement_options=payload.enhancement_options.model_dump() if payload.enhancement_options else {},
        compatibility_source="RISKS_RUN_API",
    )
    risk_params = payload.model_dump(exclude=set(AnalysisOptionsPayload.model_fields), mode="json")
    try:
        return analysis_orchestrator.run(context, risk_params=risk_params)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/profiles")
def list_algorithm_profiles(project_id: str) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    from app.services.algorithm_service import algorithm_service
    return algorithm_service.list_profiles(project_id)


@router.get("/{risk_id}")
def get_risk(project_id: str, risk_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    result = risk_service.get_risk(project_id, risk_id)
    if not result:
        raise HTTPException(status_code=404, detail="风险线索不存在")
    return result
