from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.services.flow_service import flow_service
from app.services.project_service import project_service
from app.services.flow_request_service import flow_request_service

router = APIRouter(prefix="/projects/{project_id}/flows", tags=["flows"])


class FlowRequestPayload(BaseModel):
    account_number: str
    account_name: str = ""
    bank_name: str = ""
    trace_direction: str = "unknown"
    reason: str = ""
    source_transaction_id: str = ""


class FlowRequestUpdatePayload(BaseModel):
    status: str
    note: str = ""


@router.get("/request-accounts")
def list_flow_request_accounts(project_id: str) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return flow_request_service.list_items(project_id)


@router.post("/request-accounts")
def add_flow_request_account(project_id: str, payload: FlowRequestPayload) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return flow_request_service.add_item(project_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/request-accounts/{item_id}")
def update_flow_request_account(project_id: str, item_id: str, payload: FlowRequestUpdatePayload) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = flow_request_service.update_item(project_id, item_id, payload.status, payload.note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="待调取账户不存在")
    return result


@router.get("/account-transactions")
def list_account_transactions(
    project_id: str,
    account_number: str = Query(min_length=1),
    direction: Literal["source", "destination"] = "source",
    limit: int = Query(default=500, ge=1, le=2000),
    min_amount: float = Query(default=1000, ge=0),
) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return flow_service.list_account_transactions(project_id, account_number, direction, limit, min_amount)


@router.get("/income-transactions")
def list_income_transactions(project_id: str, limit: int = Query(default=100, ge=1, le=2000)) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return flow_service.list_income_transactions(project_id, limit=limit)


@router.get("/trace-outflow/{transaction_id}")
def trace_outflow(project_id: str, transaction_id: str, window_days: int = Query(default=3, ge=1, le=90)) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = flow_service.trace_outflow(project_id, transaction_id, window_days=window_days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="交易不存在")
    return result


@router.get("/trace-inflow/{transaction_id}")
def trace_inflow(project_id: str, transaction_id: str, window_days: int = Query(default=7, ge=1, le=90)) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = flow_service.trace_inflow(project_id, transaction_id, window_days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="交易不存在")
    return result


@router.get("/trace-multi/{transaction_id}")
def trace_multi_level(
    project_id: str,
    transaction_id: str,
    window_days: int = Query(default=3, ge=1, le=90),
    max_depth: int = Query(default=3, ge=1, le=5),
    direction: Literal["source", "destination"] = "destination",
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = flow_service.trace_multi_level(project_id, transaction_id, window_days=window_days, max_depth=max_depth, direction=direction)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not result:
        raise HTTPException(status_code=404, detail="交易不存在")
    return result
