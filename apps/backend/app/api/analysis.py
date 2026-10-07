from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.services.analysis_service import analysis_service
from app.services.project_service import project_service
from app.services.statistics_service import statistics_service
from app.services.analysis_refresh_service import analysis_refresh_service
from app.services.analysis_workspace_service import analysis_workspace_service
from app.schemas.analysis import AnalysisPreviewRequest
from app.services.analysis_config_service import analysis_config_service
from app.services.analysis_orchestrator import analysis_orchestrator
from app.services.legacy_special_fund_adapter import legacy_special_fund_adapter
from app.services.clue_merge_service import clue_merge_service
from app.models.enhanced_analysis import subject_profile_option_catalog
from app.services.subject_profile_service import subject_profile_service
from app.services.special_fund_context_service import special_fund_context_service
from app.services.log_service import write_operation_log
from app.services.settings_service import settings_service
from app.services.unified_result_service import unified_result_service

router = APIRouter(prefix="/projects/{project_id}/analysis", tags=["analysis"])


@router.get("/state")
def analysis_state(project_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_refresh_service.get_state(project_id)


@router.post("/refresh")
def refresh_analysis(project_id: str, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    queued = analysis_refresh_service.queue_refresh(project_id)
    if queued["status"] == "queued":
        background_tasks.add_task(analysis_refresh_service.refresh, project_id)
    return queued


@router.post("/preview")
def analysis_preview(project_id: str, payload: AnalysisPreviewRequest) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    context = analysis_orchestrator.build_context(
        project_id,
        analysis_mode=payload.analysis_mode,
        main_subject_id=payload.main_subject_id,
        scenario_scope=payload.scenario_scope,
        enable_special_fund_context=payload.enable_special_fund_context,
        enhancement_options=payload.enhancement_options.model_dump() if payload.enhancement_options else {},
        compatibility_source="ANALYSIS_PREVIEW_API",
    )
    return analysis_orchestrator.preview(context)


@router.get("/config-snapshots")
def analysis_config_snapshots(project_id: str, limit: int = Query(default=50, ge=1, le=500)) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_config_service.list_snapshots(project_id, limit)


@router.post("/config-snapshots/{snapshot_id}/restore")
def restore_analysis_config_snapshot(project_id: str, snapshot_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    snapshot = analysis_config_service.get_snapshot(project_id, snapshot_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="分析记录不存在")
    write_operation_log(
        project_id=project_id,
        user_id=None,
        action_type="ANALYSIS_CONFIG_RESTORED",
        target_type="analysis_config_snapshot",
        target_id=snapshot_id,
        detail={
            "analysis_mode": snapshot["analysis_mode"],
            "main_subject_id": snapshot.get("main_subject_id"),
            "scenario_scope": snapshot["scenario_scope"],
        },
    )
    return snapshot


@router.get("/special-fund-anomalies")
def special_fund_anomalies(
    project_id: str,
    analysis_config_snapshot_id: str | None = None,
    summary: bool = False,
) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if summary:
        return legacy_special_fund_adapter.list_anomalies(
            project_id, analysis_config_snapshot_id, summary=True
        )
    return legacy_special_fund_adapter.list_anomalies(project_id, analysis_config_snapshot_id)


@router.get("/special-fund-anomalies/{anomaly_id}")
def special_fund_anomaly_detail(project_id: str, anomaly_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    result = legacy_special_fund_adapter.get_anomaly(project_id, anomaly_id)
    if not result:
        raise HTTPException(status_code=404, detail="专项资金线索不存在")
    return result


class SpecialFundAnomalyReviewPayload(BaseModel):
    status: str
    conclusion: str | None = None


@router.patch("/special-fund-anomalies/{anomaly_id}")
def review_special_fund_anomaly(
    project_id: str,
    anomaly_id: str,
    payload: SpecialFundAnomalyReviewPayload,
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return legacy_special_fund_adapter.review(project_id, anomaly_id, payload.status, payload.conclusion)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


class SavedFilterPayload(BaseModel):
    page_key: str = "statistics"
    name: str
    filter: dict = Field(default_factory=dict)


class SnapshotPayload(BaseModel):
    name: str
    snapshot_type: str
    scope: dict = Field(default_factory=dict)
    result: dict = Field(default_factory=dict)


class InternalTransferConfirmPayload(BaseModel):
    person_id: str
    transaction_ids: list[str] = Field(min_length=1, max_length=500)


class SubjectEnhancedProfilePayload(BaseModel):
    subject_type: str
    legal_status_tags: list[str] = Field(default_factory=list)
    legal_status_confidence: float | None = Field(default=None, ge=0, le=1)
    legal_status_verification: str = "pending"
    organization_id: str | None = None
    organization_type: str | None = None
    organization_ownership_type: str | None = None
    position_name: str | None = None
    position_level: str | None = None
    appointment_source: str | None = None
    role_start_date: str | None = None
    role_end_date: str | None = None
    public_duty_status: str | None = None
    public_duty_confidence: float | None = Field(default=None, ge=0, le=1)
    related_person_ids: list[str] = Field(default_factory=list)
    controlled_account_ids: list[str] = Field(default_factory=list)
    controlled_company_ids: list[str] = Field(default_factory=list)
    information_source_ids: list[str] = Field(default_factory=list)
    verification_status: str = "pending"
    information_nature: str = "case_assessment"
    verified_by: str | None = None
    verified_at: str | None = None
    created_by: str | None = None
    authorities: list[dict] = Field(default_factory=list)
    resources: list[dict] = Field(default_factory=list)
    duty_events: list[dict] = Field(default_factory=list)


class SpecialFundContextPayload(BaseModel):
    id: str | None = None
    fund_program_name: str
    fund_program_id: str | None = None
    fund_type: str
    fund_policy_id: str | None = None
    fund_policy_version: str | None = None
    fund_source: str | None = None
    fund_purpose: str | None = None
    restricted_use: str | None = None
    allocation_batch_id: str | None = None
    allocation_amount: float | None = None
    allocation_date: str | None = None
    disbursement_account_id: str | None = None
    receiving_account_id: str | None = None
    beneficiary_person_id: str | None = None
    beneficiary_company_id: str | None = None
    beneficiary_qualification: str | None = None
    application_id: str | None = None
    approved_amount: float | None = None
    paid_amount: float | None = None
    payment_date: str | None = None
    project_name: str | None = None
    fund_project_id: str | None = None
    acceptance_event_id: str | None = None
    contract_id: str | None = None
    invoice_ids: list[str] = Field(default_factory=list)
    reviewer_ids: list[str] = Field(default_factory=list)
    approver_ids: list[str] = Field(default_factory=list)
    handler_ids: list[str] = Field(default_factory=list)
    source_document_ids: list[str] = Field(default_factory=list)
    data_completeness: float | None = Field(default=None, ge=0, le=1)
    calculate_completeness: bool = False
    verification_status: str = "pending"


class EnhancedClueReviewPayload(BaseModel):
    status: str
    conclusion: str | None = None


@router.get("/subject-profile-options")
def subject_profile_options(project_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return subject_profile_option_catalog()


@router.get("/subject-profiles/{person_id}")
def subject_enhanced_profile(project_id: str, person_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    profile = subject_profile_service.get_profile(project_id, person_id)
    if not profile:
        raise HTTPException(status_code=404, detail="尚未建立主体身份与职权画像")
    return profile


@router.put("/subject-profiles/{person_id}")
def save_subject_enhanced_profile(
    project_id: str,
    person_id: str,
    payload: SubjectEnhancedProfilePayload,
    background_tasks: BackgroundTasks,
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = subject_profile_service.save_profile(project_id, person_id, payload.model_dump())
        queued = analysis_refresh_service.queue_refresh(project_id)
        if queued["status"] == "queued":
            background_tasks.add_task(analysis_refresh_service.refresh, project_id)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/enhanced-clues")
def enhanced_clues(
    project_id: str,
    analysis_config_snapshot_id: str | None = None,
    summary: bool = False,
) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if summary:
        return clue_merge_service.list(project_id, analysis_config_snapshot_id, summary=True)
    return clue_merge_service.list(project_id, analysis_config_snapshot_id)


@router.get("/unified-clues")
def unified_clues(project_id: str, summary: bool = False) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if not settings_service.get().get("enable_unified_clue_merge"):
        return []
    return (
        unified_result_service.list(project_id, summary=True)
        if summary
        else unified_result_service.list(project_id)
    )


@router.get("/enhanced-clues/{clue_id}")
def enhanced_clue_detail(project_id: str, clue_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    result = clue_merge_service.get(project_id, clue_id)
    if not result:
        raise HTTPException(status_code=404, detail="主体增强线索不存在")
    return result


@router.get("/unified-clues/{clue_id}")
def unified_clue_detail(project_id: str, clue_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if not settings_service.get().get("enable_unified_clue_merge"):
        raise HTTPException(status_code=404, detail="合并线索功能未启用")
    result = unified_result_service.get(project_id, clue_id)
    if not result:
        raise HTTPException(status_code=404, detail="合并线索不存在")
    return result


@router.patch("/enhanced-clues/{clue_id}")
def review_enhanced_clue(project_id: str, clue_id: str, payload: EnhancedClueReviewPayload) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return clue_merge_service.review(project_id, clue_id, payload.status, payload.conclusion)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/special-fund-contexts")
def special_fund_contexts(project_id: str) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return special_fund_context_service.list(project_id)


@router.post("/special-fund-contexts")
def save_special_fund_context(
    project_id: str, payload: SpecialFundContextPayload, background_tasks: BackgroundTasks,
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = special_fund_context_service.save(project_id, payload.model_dump())
        queued = analysis_refresh_service.queue_refresh(project_id)
        if queued["status"] == "queued":
            background_tasks.add_task(analysis_refresh_service.refresh, project_id)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/special-fund-contexts/{context_id}")
def delete_special_fund_context(
    project_id: str, context_id: str, background_tasks: BackgroundTasks,
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        special_fund_context_service.delete(project_id, context_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    queued = analysis_refresh_service.queue_refresh(project_id)
    if queued["status"] == "queued":
        background_tasks.add_task(analysis_refresh_service.refresh, project_id)
    return {"deleted": True, "id": context_id}


@router.get("/accounts")
def account_summaries(project_id: str) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_service.account_summaries(project_id)


@router.get("/people")
def person_summaries(project_id: str) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_service.person_summaries(project_id)


@router.get("/people/profile")
def person_profile(project_id: str, person_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_service.person_profile(project_id, person_id)


@router.get("/organizations")
def organization_summaries(project_id: str) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_service.organization_summaries(project_id)


@router.get("/organizations/profile")
def organization_profile(project_id: str, organization_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_service.organization_profile(project_id, organization_id)


@router.post("/people/internal-transfers/confirm")
def confirm_internal_transfers(
    project_id: str, payload: InternalTransferConfirmPayload, background_tasks: BackgroundTasks,
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    result = analysis_service.confirm_internal_transfers(project_id, payload.person_id, payload.transaction_ids)
    if not result["updated_count"]:
        raise HTTPException(status_code=400, detail="没有找到可确认的流水")
    queued = analysis_refresh_service.queue_refresh(project_id)
    if queued["status"] == "queued":
        background_tasks.add_task(analysis_refresh_service.refresh, project_id)
    return result


@router.get("/accounts/monthly-trend")
def account_monthly_trend(project_id: str, account_number: str | None = None) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_service.account_monthly_trend(project_id, account_number=account_number)


@router.get("/accounts/profile")
def account_profile(project_id: str, account_number: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_service.account_profile(project_id, account_number)


@router.get("/counterparties")
def counterparty_rankings(
    project_id: str,
    account_number: str | None = None,
    scope_type: str = "account",
    scope_id: str | None = None,
    include_unknown: bool = False,
    include_internal: bool = False,
    include_platform: bool = False,
) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_service.counterparty_rankings(
        project_id,
        account_number,
        scope_type,
        scope_id,
        include_unknown=include_unknown,
        include_internal=include_internal,
        include_platform=include_platform,
    )


@router.get("/counterparties/transactions")
def counterparty_transactions(
    project_id: str,
    group_key: str,
    account_number: str | None = None,
    scope_type: str = "account",
    scope_id: str | None = None,
    limit: int = Query(default=300, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return analysis_service.counterparty_transactions(
            project_id, group_key, account_number, scope_type, scope_id, limit, offset
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/statistics/catalog")
def statistics_catalog(
    project_id: str,
    scope_type: str = "project",
    scope_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    direction: str | None = None,
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return statistics_service.catalog(project_id, scope_type, scope_id, start_date, end_date, direction)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/statistics/fields")
def field_statistics(
    project_id: str,
    field_key: str,
    scope_type: str = "project",
    scope_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    direction: str | None = None,
    include_unknown: bool = False,
    include_internal: bool = False,
    include_platform: bool = False,
    limit: int = Query(default=500, ge=20, le=2000),
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return statistics_service.field_statistics(
            project_id, field_key, scope_type, scope_id, start_date, end_date, direction,
            include_unknown, include_internal, include_platform, limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/statistics/time")
def time_statistics(
    project_id: str,
    granularity: str = "month",
    scope_type: str = "project",
    scope_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    direction: str | None = None,
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return statistics_service.time_statistics(project_id, granularity, scope_type, scope_id, start_date, end_date, direction)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/statistics/drilldown")
def statistics_drilldown(
    project_id: str,
    scope_type: str = "project",
    scope_id: str | None = None,
    field_key: str | None = None,
    value: str | None = None,
    granularity: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    direction: str | None = None,
    limit: int = Query(default=300, ge=20, le=1000),
    offset: int = Query(default=0, ge=0),
    include_unknown: bool = True,
    include_internal: bool = True,
    include_platform: bool = True,
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return statistics_service.drilldown(
            project_id, scope_type, scope_id, field_key, value, granularity,
            start_date, end_date, direction, limit, offset, include_unknown, include_internal, include_platform,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/workspace/filters")
def list_saved_filters(project_id: str, page_key: str = "statistics") -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_workspace_service.list_filters(project_id, page_key)


@router.post("/workspace/filters")
def save_filter(project_id: str, payload: SavedFilterPayload) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return analysis_workspace_service.save_filter(project_id, payload.page_key, payload.name, payload.filter)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/workspace/filters/{filter_id}")
def delete_filter(project_id: str, filter_id: str) -> dict:
    if not analysis_workspace_service.delete_filter(project_id, filter_id):
        raise HTTPException(status_code=404, detail="筛选方案不存在")
    return {"deleted": True}


@router.get("/workspace/snapshots")
def list_snapshots(project_id: str, snapshot_type: str | None = None) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return analysis_workspace_service.list_snapshots(project_id, snapshot_type)


@router.post("/workspace/snapshots")
def save_snapshot(project_id: str, payload: SnapshotPayload) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return analysis_workspace_service.save_snapshot(project_id, payload.name, payload.snapshot_type, payload.scope, payload.result)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/workspace/snapshots/{snapshot_id}")
def delete_snapshot(project_id: str, snapshot_id: str) -> dict:
    if not analysis_workspace_service.delete_snapshot(project_id, snapshot_id):
        raise HTTPException(status_code=404, detail="分析快照不存在")
    return {"deleted": True}


@router.get("/statistics/export")
def export_statistics(
    project_id: str,
    mode: str = "field",
    scope_type: str = "project",
    scope_id: str | None = None,
    field_key: str = "counterparty_name",
    granularity: str = "month",
    start_date: str | None = None,
    end_date: str | None = None,
    direction: str | None = None,
    include_unknown: bool = False,
    include_internal: bool = False,
    include_platform: bool = False,
) -> FileResponse:
    try:
        path = statistics_service.export_xlsx(
            project_id, mode, scope_type, scope_id, field_key, granularity,
            start_date, end_date, direction, include_unknown, include_internal, include_platform,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return FileResponse(path=path, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", filename=path.name)
