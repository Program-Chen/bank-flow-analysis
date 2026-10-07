from fastapi import APIRouter, HTTPException, Query

from app.services.search_service import search_service

router = APIRouter(prefix="/search", tags=["search"])


@router.get("")
def search(
    keyword: str | None = None,
    project_id: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    min_amount: float | None = Query(default=None, ge=0),
    max_amount: float | None = Query(default=None, ge=0),
    limit: int = Query(default=200, ge=1, le=500),
) -> dict:
    try:
        return search_service.search(
            keyword=keyword,
            project_id=project_id,
            start_date=start_date,
            end_date=end_date,
            min_amount=min_amount,
            max_amount=max_amount,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
