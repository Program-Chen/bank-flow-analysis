from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.services.project_service import project_service
from app.services.tag_service import tag_service

router = APIRouter(prefix="/projects/{project_id}/tags", tags=["tags"])
class TagCreate(BaseModel):
    target_type: str
    target_key: str
    tag_name: str = Field(min_length=1, max_length=30)
    color: str | None = None
    note: str | None = Field(default=None, max_length=500)
@router.get("")
def list_tags(project_id: str, target_type: str | None = None) -> list[dict]:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    return tag_service.list_tags(project_id, target_type)
@router.post("")
def add_tag(project_id: str, payload: TagCreate) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    return tag_service.add_tag(project_id, payload.model_dump())
@router.delete("/{tag_id}")
def delete_tag(project_id: str, tag_id: str) -> dict:
    tag_service.delete_tag(project_id, tag_id)
    return {"status": "deleted"}
