from fastapi import APIRouter
from pydantic import BaseModel

from app.services.settings_service import settings_service

router = APIRouter(prefix="/settings", tags=["settings"])


class SettingsUpdate(BaseModel):
    ocr_engine: str | None = None
    ollama_enabled: bool | None = None
    ollama_url: str | None = None
    ollama_model: str | None = None
    template_auto_threshold: int | None = None
    template_review_threshold: int | None = None
    low_confidence_threshold: float | None = None
    mask_sensitive_data: bool | None = None
    export_watermark: str | None = None
    backup_path: str | None = None
    idle_lock_minutes: int | None = None
    enable_subject_profile_enhanced_scan: bool | None = None
    enable_organization_fund_fact_detector: bool | None = None
    enable_legacy_special_fund_adapter: bool | None = None
    enable_special_fund_detail_detectors: bool | None = None
    enable_unified_clue_merge: bool | None = None
    enable_special_fund_auto_activation: bool | None = None
    enable_enhanced_result_ui: bool | None = None
    enable_legacy_special_fund_compatibility_api: bool | None = None
    enhanced_score_weights: dict[str, float] | None = None
    organization_fund_fact_thresholds: dict[str, float] | None = None
    special_fund_detail_thresholds: dict[str, float] | None = None


@router.get("")
def get_settings() -> dict:
    return settings_service.get()


@router.put("")
def update_settings(payload: SettingsUpdate) -> dict:
    return settings_service.update(payload.model_dump(exclude_none=True))


@router.get("/ollama/check")
def check_ollama() -> dict:
    return settings_service.check_ollama()
