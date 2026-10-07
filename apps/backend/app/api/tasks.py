import json
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from app.services.task_service import task_service
from app.services.project_service import project_service
router = APIRouter(prefix="/tasks", tags=["tasks"])
@router.get("")
def list_tasks(project_id: str | None = None, limit: int = Query(default=50, ge=1, le=200)) -> list[dict]:
    rows = task_service.list(project_id, limit)
    for row in rows:
        row["can_cancel"] = row["task_type"] == "batch_parse" and row["status"] == "running"
        row["can_retry"] = row["task_type"] == "batch_parse" and row["status"] in {"failed", "cancelled"}
    return rows

@router.post("/{task_id}/cancel")
def cancel_task(task_id: str) -> dict:
    task = task_service.cancel(task_id)
    if not task: raise HTTPException(status_code=404, detail="任务不存在")
    if task["task_type"] != "batch_parse": raise HTTPException(status_code=400, detail="该类任务不支持取消")
    return task

@router.post("/{task_id}/retry")
def retry_task(task_id: str, background_tasks: BackgroundTasks) -> dict:
    task = task_service.get(task_id)
    if not task: raise HTTPException(status_code=404, detail="任务不存在")
    if task["task_type"] != "batch_parse" or task["status"] not in {"failed", "cancelled"}:
        raise HTTPException(status_code=400, detail="当前任务不能重试")
    if not task.get("project_id") or not project_service.get_project(task["project_id"]):
        raise HTTPException(status_code=400, detail="原项目已不存在，不能重试该任务")
    detail = json.loads(task.get("detail_json") or "{}")
    new_id = task_service.start(task["project_id"], "batch_parse", "正在重新执行批量识别", detail)
    from app.services.import_service import import_service
    background_tasks.add_task(import_service.batch_parse_files, project_id=task["project_id"], source_file_ids=detail.get("source_file_ids"), reparse_processed=bool(detail.get("reparse_processed")), task_id=new_id)
    return {"task_id": new_id, "status": "running"}
