from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.nl_query_service import nl_query_service
from app.services.project_service import project_service

router = APIRouter(prefix="/projects/{project_id}/natural-query", tags=["natural-query"])

class QueryText(BaseModel): text: str = Field(min_length=1, max_length=2000)
class QueryExecute(BaseModel): conditions: dict

@router.post("/interpret")
def interpret(project_id: str, payload: QueryText) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    return nl_query_service.interpret(payload.text)

@router.post("/execute")
def execute(project_id: str, payload: QueryExecute) -> dict:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    return nl_query_service.execute(project_id, payload.conditions)
