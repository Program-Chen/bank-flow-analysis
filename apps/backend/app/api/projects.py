from fastapi import APIRouter, HTTPException

from app.schemas.project import ProjectCreate, ProjectOut, ProjectUpdate
from app.services.project_service import project_service

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("", response_model=list[ProjectOut])
def list_projects() -> list[dict]:
    return project_service.list_projects()


@router.post("", response_model=ProjectOut)
def create_project(payload: ProjectCreate) -> dict:
    try:
        return project_service.create_project(payload)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: str) -> dict:
    project = project_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(project_id: str, payload: ProjectUpdate) -> dict:
    project = project_service.update_project(project_id, payload)
    if not project:
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


@router.delete("/{project_id}")
def delete_project(project_id: str) -> dict:
    deleted = project_service.delete_project(project_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="项目不存在")
    return {"ok": True}
