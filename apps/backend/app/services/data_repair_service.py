import json
from decimal import Decimal

from app.db.duckdb import get_duckdb_connection
from app.db.duckdb_bulk import bulk_update
from app.db.sqlite import get_sqlite_connection
from app.services.account_identity_service import account_identity_service
from app.services.cleaning_service import normalize_account_number, normalize_name
from app.services.field_mapping_service import FIELD_ALIASES, normalize_header, normalize_transaction_time


REPAIR_SETTING_KEY = "internal_transaction_repair_20260714_v3"


class DataRepairService:
    """修复早期版本已入库的标准字段。

    原始字段不改动，只重建可再生的标准值和分析结果。
    """

    def __init__(self) -> None:
        self._aliases = {
            field: {normalize_header(alias) for alias in aliases}
            for field, aliases in FIELD_ALIASES.items()
        }

    def run_once(self) -> dict:
        with get_sqlite_connection() as conn:
            marker = conn.execute(
                "SELECT setting_value_json FROM app_settings WHERE setting_key = ?",
                (REPAIR_SETTING_KEY,),
            ).fetchone()
        if marker:
            try:
                return {**json.loads(marker["setting_value_json"]), "status": "already_applied"}
            except (TypeError, json.JSONDecodeError):
                return {"status": "already_applied"}

        repaired = self._repair_transactions()
        self._rebuild_affected_projects(
            repaired["affected_projects"],
            repaired["account_sources"],
            repaired["classification_projects"],
        )
        result = {
            "status": "applied",
            "transaction_count": repaired["transaction_count"],
            "project_count": len(repaired["affected_projects"]),
        }
        with get_sqlite_connection() as conn:
            conn.execute(
                """INSERT INTO app_settings(setting_key, setting_value_json, updated_at)
                   VALUES (?, ?, CURRENT_TIMESTAMP)
                   ON CONFLICT(setting_key) DO UPDATE SET
                       setting_value_json = excluded.setting_value_json,
                       updated_at = CURRENT_TIMESTAMP""",
                (REPAIR_SETTING_KEY, json.dumps(result, ensure_ascii=False)),
            )
        return result

    def _repair_transactions(self) -> dict:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT transaction_id, project_id, source_file_id,
                       account_name, account_number, card_number, transaction_time,
                       income_amount, expense_amount, normalized_fields_json, original_fields_json
                FROM transactions
                WHERE COALESCE(income_amount, 0) < 0
                   OR COALESCE(expense_amount, 0) < 0
                   OR (
                        original_fields_json IS NOT NULL AND (
                            (COALESCE(TRIM(account_number), '') = '' AND
                             (original_fields_json LIKE '%核算账号%' OR original_fields_json LIKE '%产品号%'))
                            OR (COALESCE(TRIM(account_name), '') = '' AND original_fields_json LIKE '%姓名%')
                            OR (COALESCE(TRIM(card_number), '') = '' AND original_fields_json LIKE '%产品号%')
                            OR (original_fields_json LIKE '%交易时间%' AND
                                (transaction_time IS NULL OR NOT regexp_matches(transaction_time, '^[0-2][0-9]:[0-5][0-9]:[0-5][0-9]$')))
                        )
                   )
                """
            ).fetchall()

            updates: list[list] = []
            affected_projects: set[str] = set()
            account_sources: dict[str, set[str]] = {}
            classification_projects: set[str] = set()
            for row in rows:
                raw = self._raw_fields(row[10])
                income = Decimal(str(row[7] or 0))
                expense = Decimal(str(row[8] or 0))
                direction_changed = False
                if income < 0 and expense == 0:
                    income, expense = Decimal("0"), abs(income)
                    direction_changed = True
                elif expense < 0 and income == 0:
                    income, expense = abs(expense), Decimal("0")
                    direction_changed = True

                account_name = normalize_name(row[3]) or normalize_name(self._value(raw, "account_name"))
                current_account = normalize_account_number(row[4])
                current_card = normalize_account_number(row[5])
                raw_account = normalize_account_number(self._value(raw, "account_number"))
                raw_card = normalize_account_number(self._value(raw, "card_number"))
                card_number = current_card or raw_card
                account_number = current_account or account_identity_service.canonical_number(raw_account, raw_card)
                raw_time = self._value(raw, "transaction_time")
                if raw_time not in (None, ""):
                    transaction_time = normalize_transaction_time(raw_time)
                elif self._has_field(raw, "transaction_time") and not self._is_valid_time(row[6]):
                    transaction_time = None
                else:
                    transaction_time = row[6]

                normalized_fields = self._raw_fields(row[9])
                normalized_fields["data_repair_version"] = REPAIR_SETTING_KEY
                if direction_changed:
                    normalized_fields["direction_source"] = "repaired_signed_direction"

                transaction_amount = income if income > 0 else -expense
                debit_credit_flag = "credit" if income > 0 else "debit" if expense > 0 else "none"
                old_values = (
                    normalize_name(row[3]), normalize_account_number(row[4]), normalize_account_number(row[5]),
                    row[6], Decimal(str(row[7] or 0)), Decimal(str(row[8] or 0)),
                )
                new_values = (account_name, account_number, card_number, transaction_time, income, expense)
                if old_values == new_values:
                    continue

                updates.append([
                    account_name, account_number, card_number, transaction_time,
                    income, expense, transaction_amount, debit_credit_flag,
                    json.dumps(normalized_fields, ensure_ascii=False), row[0], row[1],
                ])
                project_id, source_file_id = str(row[1]), str(row[2])
                affected_projects.add(project_id)
                if old_values[:3] != new_values[:3]:
                    account_sources.setdefault(project_id, set()).add(source_file_id)
                    classification_projects.add(project_id)
                if direction_changed:
                    classification_projects.add(project_id)

            if updates:
                bulk_update(
                    conn,
                    "transactions",
                    [
                        "account_name", "account_number", "card_number", "transaction_time",
                        "income_amount", "expense_amount", "transaction_amount", "debit_credit_flag",
                        "normalized_fields_json", "transaction_id", "project_id",
                    ],
                    ["transaction_id", "project_id"],
                    updates,
                    # 修复器已预先精确筛选主键；大批提交可避免每400笔重复扫描亿级大表。
                    chunk_size=10000,
                )
        return {
            "transaction_count": len(updates),
            "affected_projects": affected_projects,
            "account_sources": account_sources,
            "classification_projects": classification_projects,
        }

    def _rebuild_affected_projects(
        self,
        affected_projects: set[str],
        account_sources: dict[str, set[str]],
        classification_projects: set[str],
    ) -> None:
        if not affected_projects:
            return
        from app.services.account_canonicalization_service import account_canonicalization_service
        from app.services.analysis_refresh_service import analysis_refresh_service
        from app.services.entity_service import entity_service
        from app.services.extended_field_service import extended_field_service
        from app.services.fund_source_service import fund_source_service

        for project_id in affected_projects:
            for source_file_id in account_sources.get(project_id, set()):
                entity_service.reconcile_statement_accounts(project_id, source_file_id)
            if project_id in account_sources:
                account_canonicalization_service.canonicalize_project(project_id)
            if project_id in classification_projects:
                fund_source_service.classify_project(project_id)
                extended_field_service.enrich_project(project_id, force=True)
            analysis_refresh_service.mark_changed(project_id, "升级修复历史流水的收支方向、账户和交易时间")

    def _value(self, raw: dict, field: str):
        aliases = self._aliases.get(field, set())
        for key, value in raw.items():
            if normalize_header(key) in aliases and value not in (None, ""):
                return value
        return None

    def _has_field(self, raw: dict, field: str) -> bool:
        aliases = self._aliases.get(field, set())
        return any(normalize_header(key) in aliases for key in raw)

    @staticmethod
    def _is_valid_time(value) -> bool:
        import re
        return bool(re.fullmatch(r"[0-2][0-9]:[0-5][0-9]:[0-5][0-9]", str(value or "")))

    @staticmethod
    def _raw_fields(payload) -> dict:
        try:
            value = json.loads(payload or "{}")
            return value if isinstance(value, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}


data_repair_service = DataRepairService()
