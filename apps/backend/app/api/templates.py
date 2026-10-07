from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.project_service import project_service
from app.services.template_service import template_service
from app.services.import_service import import_service

router = APIRouter(prefix="/templates", tags=["templates"])


class TemplateCreate(BaseModel):
    template_name: str = Field(min_length=1, max_length=120)
    bank_name: str = "未识别银行"
    template_version: str = "1.0"
    file_type: str
    export_channel: str | None = None
    orientation: str | None = None
    page_size: str | None = None
    text_features: dict = {}
    header_features: dict = {}
    layout_features: dict = {}
    structure_features: dict = {}
    field_mapping: dict
    match_threshold: float = 70


@router.get("")
def list_templates() -> list[dict]:
    return template_service.list_templates()


@router.get("/preview")
def preview_file(project_id: str, source_file_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return template_service.preview_file(project_id, source_file_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/match")
def match_file(project_id: str, source_file_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    source_file = import_service.get_file(project_id, source_file_id)
    if not source_file:
        raise HTTPException(status_code=404, detail="文件不存在")
    try:
        return template_service.match_file(source_file)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"模板匹配失败：{exc}") from exc


@router.post("")
def create_template(payload: TemplateCreate) -> dict:
    return template_service.create_template(payload.model_dump())


@router.put("/{template_id}")
def update_template(template_id: str, payload: TemplateCreate) -> dict:
    result = template_service.update_template(template_id, payload.model_dump())
    if not result:
        raise HTTPException(status_code=404, detail="模板不存在")
    return result
