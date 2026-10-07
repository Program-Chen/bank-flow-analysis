from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.graph_service import graph_service
from app.services.project_service import project_service

router = APIRouter(prefix="/projects/{project_id}/graph", tags=["graph"])


class RelationTransactionsRequest(BaseModel):
    relation_node_id: str = Field(min_length=1)
    source_accounts: list[str] = Field(min_length=1, max_length=2000)
    edge_type: str
    start_date: str | None = None
    end_date: str | None = None
    limit: int = Field(default=500, ge=1, le=5000)
    load_all: bool = False


@router.get("")
def get_project_graph(
    project_id: str,
    min_amount: float = Query(default=10000, ge=0),
    min_count: int = Query(default=3, ge=1, le=100000),
    start_date: str | None = None,
    end_date: str | None = None,
    scope_type: str = "project",
    scope_id: str | None = None,
    include_unknown: bool = False,
    include_platform: bool = False,
    include_internal: bool = False,
    max_edges: int = Query(default=120, ge=20, le=300),
    direction: str = "all",
    public_fund_only: bool = False,
) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if scope_type not in {"project", "person", "organization", "account"}:
        raise HTTPException(status_code=400, detail="图谱分析范围无效")
    if direction not in {"all", "income", "expense"}:
        raise HTTPException(status_code=400, detail="资金方向无效")
    return graph_service.build_project_graph(
        project_id, min_amount=min_amount, min_count=min_count, start_date=start_date, end_date=end_date,
        scope_type=scope_type, scope_id=scope_id, include_unknown=include_unknown,
        include_platform=include_platform, include_internal=include_internal, max_edges=max_edges,
        direction=direction, public_fund_only=public_fund_only,
    )


@router.get("/edge-transactions")
def get_edge_transactions(
    project_id: str,
    edge_type: str,
    transaction_ids: list[str] = Query(default=[]),
) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if edge_type not in {"income", "expense", "both"}:
        raise HTTPException(status_code=400, detail="关系方向无效")
    if len(transaction_ids) > 500:
        raise HTTPException(status_code=400, detail="单条关系明细最多查看500笔")
    return graph_service.list_edge_transactions(project_id, transaction_ids, edge_type)


@router.post("/relation-transactions")
def get_relation_transactions(project_id: str, payload: RelationTransactionsRequest) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if payload.edge_type not in {"income", "expense", "both"}:
        raise HTTPException(status_code=400, detail="关系方向无效")
    return graph_service.list_relation_transactions(
        project_id, payload.relation_node_id, payload.source_accounts, payload.edge_type,
        payload.start_date, payload.end_date, limit=None if payload.load_all else payload.limit,
    )
