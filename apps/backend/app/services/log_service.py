import json
import hashlib
import re
import uuid

from app.db.sqlite import get_sqlite_connection


HISTORICAL_LOG_SANITIZATION_KEY = "operation_log_sensitive_data_sanitized_20260715_v1"


_SENSITIVE_KEYS = {
    "account_number", "card_number", "counterparty_account", "counterparty_card_number",
    "id_card_no", "identity_number", "phone", "mobile", "bank_account",
}
_LONG_NUMBER = re.compile(r"(?<!\d)(\d{10,30})(?!\d)")
_IDENTITY_NUMBER = re.compile(r"(?<![0-9A-Za-z])(\d{17}[0-9Xx])(?![0-9A-Za-z])")


def _mask_identifier(value: str) -> str:
    text = str(value or "")
    compact = re.sub(r"\s+", "", text)
    if len(compact) <= 4:
        return "*" * len(compact)
    return f"{compact[:2]}{'*' * min(12, len(compact) - 6)}{compact[-4:]}"


def _sanitize_text(value: str) -> str:
    masked = _IDENTITY_NUMBER.sub(lambda match: _mask_identifier(match.group(1)), value)
    return _LONG_NUMBER.sub(lambda match: _mask_identifier(match.group(1)), masked)


def _sanitize_detail(value, key: str | None = None):
    if isinstance(value, dict):
        return {item_key: _sanitize_detail(item_value, item_key) for item_key, item_value in value.items()}
    if isinstance(value, list):
        return [_sanitize_detail(item, key) for item in value]
    if isinstance(value, tuple):
        return [_sanitize_detail(item, key) for item in value]
    if isinstance(value, str):
        if key and key.lower() in _SENSITIVE_KEYS:
            return _mask_identifier(value)
        return _sanitize_text(value)
    return value


def _safe_target_id(target_type: str, target_id: str | None) -> str | None:
    if not target_id or target_type not in {"bank_account", "bank_card"}:
        return target_id
    digest = hashlib.sha256(target_id.encode("utf-8")).hexdigest()[:12]
    compact = re.sub(r"\D", "", target_id)
    suffix = compact[-4:] if compact else "none"
    return f"masked:{digest}:{suffix}"


def write_operation_log(
    *,
    project_id: str | None,
    user_id: str | None,
    action_type: str,
    target_type: str,
    target_id: str | None,
    detail: dict,
) -> None:
    with get_sqlite_connection() as conn:
        conn.execute(
            """
            INSERT INTO operation_logs
            (id, project_id, user_id, action_type, target_type, target_id, detail_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                project_id,
                user_id,
                action_type,
                target_type,
                _safe_target_id(target_type, target_id),
                json.dumps(_sanitize_detail(detail), ensure_ascii=False),
            ),
        )


def sanitize_historical_operation_logs_once() -> dict:
    with get_sqlite_connection() as conn:
        marker = conn.execute(
            "SELECT setting_value_json FROM app_settings WHERE setting_key = ?",
            (HISTORICAL_LOG_SANITIZATION_KEY,),
        ).fetchone()
        if marker:
            try:
                payload = json.loads(marker["setting_value_json"] or "{}")
            except (TypeError, json.JSONDecodeError):
                payload = {}
            payload.pop("status", None)
            return {**payload, "status": "already_applied"}

        rows = conn.execute(
            "SELECT id, target_type, target_id, detail_json FROM operation_logs"
        ).fetchall()
        updates = []
        for row in rows:
            safe_target_id = _safe_target_id(row["target_type"], row["target_id"])
            try:
                detail = json.loads(row["detail_json"] or "{}")
            except (TypeError, json.JSONDecodeError):
                detail = {"legacy_detail": _sanitize_text(str(row["detail_json"] or ""))}
            safe_detail_json = json.dumps(_sanitize_detail(detail), ensure_ascii=False)
            if safe_target_id != row["target_id"] or safe_detail_json != row["detail_json"]:
                updates.append((safe_target_id, safe_detail_json, row["id"]))
        if updates:
            conn.executemany(
                "UPDATE operation_logs SET target_id = ?, detail_json = ? WHERE id = ?",
                updates,
            )
        marker_payload = {"scanned_count": len(rows), "updated_count": len(updates)}
        conn.execute(
            """INSERT INTO app_settings(setting_key, setting_value_json, updated_at)
               VALUES (?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(setting_key) DO UPDATE SET
                   setting_value_json = excluded.setting_value_json,
                   updated_at = CURRENT_TIMESTAMP""",
            (HISTORICAL_LOG_SANITIZATION_KEY, json.dumps(marker_payload, ensure_ascii=False)),
        )
    return {"status": "applied", **marker_payload}
