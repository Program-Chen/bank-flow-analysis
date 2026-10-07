from pydantic import BaseModel
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query

from app.services.project_service import project_service
from app.services.review_service import review_service

router = APIRouter(prefix="/projects/{project_id}/review-tasks", tags=["review"])


class ReviewTaskUpdate(BaseModel):
    status: str
    conclusion: str | None = None


class ReviewCorrection(BaseModel):
    transaction_date: str | None = None
    transaction_time: str | None = None
    account_name: str | None = None
    account_number: str | None = None
    bank_name: str | None = None
    income_amount: str | float | int | None = None
    expense_amount: str | float | int | None = None
    balance: str | float | int | None = None
    counterparty_name: str | None = None
    counterparty_account: str | None = None
    counterparty_bank: str | None = None
    transaction_summary: str | None = None


@router.get("")
def list_review_tasks(
    project_id: str,
    status: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=500),
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return review_service.list_review_tasks(project_id, status=status, page=page, page_size=page_size)


@router.patch("/{task_id}")
def update_review_task(project_id: str, task_id: str, payload: ReviewTaskUpdate, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        task = review_service.update_task_status(
            project_id=project_id,
            task_id=task_id,
            status=payload.status,
            conclusion=payload.conclusion,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not task:
        raise HTTPException(status_code=404, detail="复核任务不存在")
    if payload.status == "confirmed" and task.get("transaction_id"):
        from app.services.analysis_refresh_service import analysis_refresh_service
        background_tasks.add_task(analysis_refresh_service.refresh, project_id)
    return task


@router.post("/{task_id}/correct")
def correct_review_task(project_id: str, task_id: str, payload: ReviewCorrection, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        transaction = review_service.correct_transaction_for_task(
            project_id=project_id,
            task_id=task_id,
            transaction_payload=payload.model_dump(exclude_unset=True),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not transaction:
        raise HTTPException(status_code=404, detail="复核任务不存在")
    from app.services.analysis_refresh_service import analysis_refresh_service
    background_tasks.add_task(analysis_refresh_service.refresh, project_id)
    return transaction
