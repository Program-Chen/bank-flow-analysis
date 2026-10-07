from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

from app.services.entity_service import entity_service
from app.services.project_service import project_service
from app.services.analysis_refresh_service import analysis_refresh_service

router = APIRouter(prefix="/projects/{project_id}/entities", tags=["entities"])


def _queue_analysis_refresh(project_id: str, background_tasks: BackgroundTasks) -> None:
    queued = analysis_refresh_service.queue_refresh(project_id)
    if queued["status"] == "queued":
        background_tasks.add_task(analysis_refresh_service.refresh, project_id)

class ParseTextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=20000)

class ConfirmEntitiesRequest(BaseModel):
    batch_id: str
    result: dict

class EntityMergeRequest(BaseModel):
    entity_type: str
    source_id: str
    target_id: str

class AccountOwnershipUpdate(BaseModel):
    decision: str = "confirm"
    owner_entity_type: str | None = None
    owner_entity_id: str | None = None
    owner_name: str | None = None
    excluded_owner_entity_type: str | None = None
    excluded_owner_entity_id: str | None = None
    reason: str | None = None
    verification_status: str = "verified"
    valid_from: str | None = None
    valid_to: str | None = None
    confidence: float = Field(default=1.0, ge=0, le=1)
    source_text: str | None = None

class PersonProfileUpdate(BaseModel):
    person_name: str | None = None
    aliases: list[str] | str | None = None
    gender: str | None = None
    birth_date: str | None = None
    nationality: str | None = None
    id_card_no: str | None = None
    phone: str | None = None
    household_address: str | None = None
    current_address: str | None = None
    work_unit: str | None = None
    department: str | None = None
    job_title: str | None = None
    occupation: str | None = None
    is_public_official: bool | None = None
    annual_income: float | None = None
    role_tag: str | None = None
    case_role: str | None = None
    fund_role: str | None = None
    economic_profile: str | None = None
    information_attribute: str | None = None
    verification_status: str | None = None
    source_type: str | None = None
    source_text: str | None = None

class EntityRelationUpdate(BaseModel):
    relation_type: str | None = None
    valid_from: str | None = None
    valid_to: str | None = None
    information_attribute: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    verification_status: str | None = None
    source_text: str | None = None

@router.post("/nlp/parse")
def parse_text(project_id: str, payload: ParseTextRequest) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    return entity_service.parse_text(project_id, payload.text)

@router.post("/nlp/confirm")
def confirm(project_id: str, payload: ConfirmEntitiesRequest, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    result = entity_service.confirm(project_id, payload.model_dump())
    background_tasks.add_task(entity_service.rebuild_after_ownership_change, project_id)
    return result

@router.post("/merge")
def merge(project_id: str, payload: EntityMergeRequest, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = entity_service.merge_entities(project_id, **payload.model_dump())
        background_tasks.add_task(entity_service.rebuild_after_ownership_change, project_id)
        return result
    except ValueError as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.get("")
def list_entities(project_id: str, entity_type: str = "person") -> list[dict]:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    try: return entity_service.list_entities(project_id, entity_type)
    except ValueError as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.get("/persons/{person_id}/profile")
def person_profile(project_id: str, person_id: str) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    try: return entity_service.get_person_profile(project_id, person_id)
    except ValueError as exc: raise HTTPException(status_code=404, detail=str(exc)) from exc

@router.put("/persons/{person_id}/profile")
def update_person_profile(
    project_id: str, person_id: str, payload: PersonProfileUpdate, background_tasks: BackgroundTasks,
) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = entity_service.update_person_profile(project_id, person_id, payload.model_dump(exclude_unset=True))
        _queue_analysis_refresh(project_id, background_tasks)
        return result
    except ValueError as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.put("/relations/{relation_id}")
def update_relation(
    project_id: str, relation_id: str, payload: EntityRelationUpdate, background_tasks: BackgroundTasks,
) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = entity_service.update_relation(project_id, relation_id, payload.model_dump(exclude_unset=True))
        _queue_analysis_refresh(project_id, background_tasks)
        return result
    except ValueError as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.get("/file-ownerships")
def file_ownerships(project_id: str, source_file_id: str) -> list[dict]:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    return entity_service.list_file_ownerships(project_id, source_file_id)

@router.put("/accounts/{account_id}/ownership")
def update_account_ownership(project_id: str, account_id: str, payload: AccountOwnershipUpdate, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = entity_service.update_account_ownership(project_id, account_id, **payload.model_dump())
        background_tasks.add_task(entity_service.rebuild_after_ownership_change, project_id)
        return result
    except ValueError as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.get("/merge-history")
def merge_history(project_id: str) -> list[dict]:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    return entity_service.list_merge_history(project_id)

@router.get("/merge-preview")
def merge_preview(project_id: str, entity_type: str, source_id: str, target_id: str) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    try: return entity_service.merge_preview(project_id, entity_type, source_id, target_id)
    except ValueError as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc

@router.post("/merge/{history_id}/undo")
def undo_merge(project_id: str, history_id: str, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = entity_service.undo_merge(project_id, history_id)
        background_tasks.add_task(entity_service.rebuild_after_ownership_change, project_id)
        return result
    except ValueError as exc: raise HTTPException(status_code=400, detail=str(exc)) from exc
