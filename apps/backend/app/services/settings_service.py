import json
import urllib.error
import urllib.request

from app.db.sqlite import get_sqlite_connection
from app.services.log_service import write_operation_log
from app.services.ocr_service import ocr_service


DEFAULT_SETTINGS = {
    "offline_mode": True,
    "ocr_engine": "auto",
    "ollama_enabled": True,
    "ollama_url": "http://127.0.0.1:11434",
    "ollama_model": "qwen2.5:7b",
    "template_auto_threshold": 90,
    "template_review_threshold": 70,
    "low_confidence_threshold": 0.80,
    "mask_sensitive_data": True,
    "export_watermark": "内部工作资料",
    "backup_path": "",
    "idle_lock_minutes": 30,
    "enable_subject_profile_enhanced_scan": False,
    "enable_organization_fund_fact_detector": False,
    "enable_legacy_special_fund_adapter": False,
    "enable_special_fund_detail_detectors": False,
    "enable_unified_clue_merge": False,
    "enable_special_fund_auto_activation": False,
    "enable_enhanced_result_ui": False,
    "enable_legacy_special_fund_compatibility_api": True,
    "special_fund_detail_thresholds": {
        "minimum_amount": 10000,
        "fast_out_window_days": 3,
        "fast_out_ratio": 0.8,
        "return_window_days": 7,
        "return_max_depth": 3,
        "return_ratio": 0.3,
        "concentration_min_source_accounts": 3,
        "concentration_min_amount": 30000,
        "max_source_transactions": 1000,
    },
    "organization_fund_fact_thresholds": {
        "minimum_amount": 50000,
    },
    "enhanced_score_weights": {
        "authority": 0.10,
        "relationship": 0.08,
        "event": 0.07,
        "max_profile_increment": 30.0,
        "manual_counterevidence_penalty": 15.0,
        "evidence_warning_threshold": 60.0,
        "transaction_quality_warning_threshold": 70.0,
    },
}


class SettingsService:
    def get(self) -> dict:
        result = dict(DEFAULT_SETTINGS)
        with get_sqlite_connection() as conn:
            rows = conn.execute("SELECT setting_key, setting_value_json FROM app_settings").fetchall()
        for row in rows:
            try:
                value = json.loads(row["setting_value_json"])
                default_value = DEFAULT_SETTINGS.get(row["setting_key"])
                if isinstance(default_value, dict) and isinstance(value, dict):
                    result[row["setting_key"]] = {**default_value, **value}
                else:
                    result[row["setting_key"]] = value
            except json.JSONDecodeError:
                continue
        result["ocr_engines"] = ocr_service.available_engines()
        return result

    def update(self, payload: dict) -> dict:
        allowed = set(DEFAULT_SETTINGS)
        normalized = {key: value for key, value in payload.items() if key in allowed}
        current = self.get()
        for key, value in list(normalized.items()):
            if isinstance(DEFAULT_SETTINGS.get(key), dict) and isinstance(value, dict):
                normalized[key] = {**current.get(key, {}), **value}
        dependency_adjustments: list[dict[str, str]] = []
        dependency_rules = (
            (
                "enable_subject_profile_enhanced_scan", "enable_enhanced_result_ui",
                "主体增强扫描需要增强结果界面",
            ),
            (
                "enable_organization_fund_fact_detector", "enable_subject_profile_enhanced_scan",
                "单位资金事实检测需要主体增强扫描",
            ),
            (
                "enable_unified_clue_merge", "enable_enhanced_result_ui",
                "合并线索需要增强结果界面",
            ),
            (
                "enable_special_fund_detail_detectors", "enable_legacy_special_fund_adapter",
                "专项资金后续流向检测需要基础专项资金检测",
            ),
            (
                "enable_special_fund_auto_activation", "enable_legacy_special_fund_adapter",
                "自动启用专项资金场景需要基础专项资金检测",
            ),
        )
        changed = True
        while changed:
            changed = False
            for child, parent, reason in dependency_rules:
                child_enabled = normalized.get(child, current.get(child)) is True
                parent_enabled = normalized.get(parent, current.get(parent)) is True
                if child_enabled and not parent_enabled:
                    normalized[parent] = True
                    dependency_adjustments.append({"setting": parent, "required_by": child, "reason": reason})
                    changed = True
        with get_sqlite_connection() as conn:
            for key, value in normalized.items():
                if key not in allowed or key == "offline_mode":
                    continue
                conn.execute(
                    """INSERT INTO app_settings (setting_key, setting_value_json, updated_at)
                       VALUES (?, ?, CURRENT_TIMESTAMP)
                       ON CONFLICT(setting_key) DO UPDATE SET
                           setting_value_json = excluded.setting_value_json,
                           updated_at = CURRENT_TIMESTAMP""",
                    (key, json.dumps(value, ensure_ascii=False)),
                )
        write_operation_log(
            project_id=None,
            user_id=None,
            action_type="UPDATE_SETTINGS",
            target_type="system",
            target_id=None,
            detail={
                "keys": sorted(set(normalized) & allowed),
                "dependency_adjustments": dependency_adjustments,
            },
        )
        result = self.get()
        result["dependency_adjustments"] = dependency_adjustments
        return result

    def check_ollama(self) -> dict:
        config = self.get()
        url = str(config["ollama_url"]).rstrip("/") + "/api/tags"
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                data = json.loads(response.read().decode("utf-8"))
            models = [item.get("name", "") for item in data.get("models", [])]
            return {"available": True, "models": models, "configured_model_available": config["ollama_model"] in models}
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            return {"available": False, "models": [], "message": str(exc)}


settings_service = SettingsService()
