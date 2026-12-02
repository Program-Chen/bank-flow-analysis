from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.bank_identifier_service import bank_identifier_service


router = APIRouter(prefix="/bank-identifiers", tags=["bank-identifiers"])


class IdentifierPayload(BaseModel):
    identifier_type: str
    identifier_value: str
    bank_name: str
    branch_name: str | None = None
    bank_short_code: str | None = None
    card_type: str | None = None
    card_number_length: int | None = Field(default=None, ge=15, le=19)
    confidence: float = Field(default=0.9, ge=0.5, le=1)
    status: str = "active"
    notes: str | None = None


class RecognitionPayload(BaseModel):
    account_number: str | None = None
    card_number: str | None = None
    bank_code: str | None = None
    explicit_bank_name: str | None = None
    fallback_bank_name: str | None = None


@router.get("")
def list_identifiers(identifier_type: str | None = None, status: str | None = None,
                     keyword: str | None = None, page: int = Query(default=1, ge=1),
                     page_size: int = Query(default=50, ge=1, le=500)) -> dict:
    return bank_identifier_service.list_entries(identifier_type=identifier_type, status=status, keyword=keyword,
                                                page=page, page_size=page_size)


@router.post("")
def create_identifier(payload: IdentifierPayload) -> dict:
    try:
        return bank_identifier_service.save_entry(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.put("/{entry_id}")
def update_identifier(entry_id: str, payload: IdentifierPayload) -> dict:
    try:
        return bank_identifier_service.save_entry(payload.model_dump(), entry_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/{entry_id}")
def delete_identifier(entry_id: str) -> dict:
    try:
        return bank_identifier_service.delete_entry(entry_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/recognize")
def recognize(payload: RecognitionPayload) -> dict:
    return bank_identifier_service.recognize(**payload.model_dump())


@router.post("/apply")
def apply_to_existing(project_id: str | None = Query(default=None)) -> dict:
    return bank_identifier_service.apply_to_existing(project_id)
