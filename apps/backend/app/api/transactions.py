from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel

from app.services.project_service import project_service
from app.services.transaction_service import transaction_service
from app.services.fund_source_service import fund_source_service

router = APIRouter(prefix="/projects/{project_id}/transactions", tags=["transactions"])


class TransactionUpdate(BaseModel):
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


class FundSourceUpdate(BaseModel):
    source_type: str
    note: str | None = None


@router.get("")
def list_transactions(
    project_id: str,
    limit: int = Query(default=100, ge=1, le=5000),
    source_file_id: str | None = None,
) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return transaction_service.list_transactions(
        project_id,
        limit=limit,
        source_file_id=source_file_id,
    )


@router.get("/browse")
def browse_transactions(
    project_id: str,
    account_number: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=50000),
    keyword: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    direction: Literal["income", "expense"] | None = None,
    min_amount: float | None = Query(default=None, ge=0),
    max_amount: float | None = Query(default=None, ge=0),
    verification_status: str | None = None,
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if min_amount is not None and max_amount is not None and min_amount > max_amount:
        raise HTTPException(status_code=400, detail="最低金额不能大于最高金额")
    return transaction_service.browse_transactions(
        project_id, account_number, page=page, page_size=page_size, keyword=keyword,
        start_date=start_date, end_date=end_date, direction=direction,
        min_amount=min_amount, max_amount=max_amount,
        verification_status=verification_status,
    )


@router.get("/accounts")
def list_project_accounts(project_id: str) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return transaction_service.list_project_accounts(project_id)


@router.get("/{transaction_id}/evidence")
def get_transaction_evidence(project_id: str, transaction_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    result = transaction_service.get_transaction_evidence(project_id, transaction_id)
    if not result:
        raise HTTPException(status_code=404, detail="交易不存在")
    return result


@router.patch("/{transaction_id}/fund-source")
def update_fund_source(project_id: str, transaction_id: str, payload: FundSourceUpdate, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    result = fund_source_service.update_manual_source(project_id, transaction_id, payload.source_type, payload.note)
    if not result:
        raise HTTPException(status_code=404, detail="交易不存在")
    from app.services.analysis_refresh_service import analysis_refresh_service
    background_tasks.add_task(analysis_refresh_service.refresh, project_id)
    return result


@router.patch("/{transaction_id}")
def update_transaction(project_id: str, transaction_id: str, payload: TransactionUpdate, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        transaction = transaction_service.update_transaction_fields(
            project_id,
            transaction_id,
            payload.model_dump(exclude_unset=True),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not transaction:
        raise HTTPException(status_code=404, detail="交易不存在")
    from app.services.analysis_refresh_service import analysis_refresh_service
    background_tasks.add_task(analysis_refresh_service.refresh, project_id)
    return transaction
