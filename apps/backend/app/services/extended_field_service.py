import json
import re

from app.db.duckdb import get_duckdb_connection
from app.db.duckdb_bulk import bulk_update
from app.db.sqlite import get_sqlite_connection
from app.services.field_mapping_service import FIELD_ALIASES, normalize_header, transaction_day_labels


class ExtendedFieldService:
    def __init__(self) -> None:
        self._fields_by_alias: dict[str, list[str]] = {}
        for field, aliases in FIELD_ALIASES.items():
            for alias in aliases:
                self._fields_by_alias.setdefault(normalize_header(alias), []).append(field)

    def enrich_project(self, project_id: str, force: bool = False) -> int:
        where = "1 = 1" if force else (
            "(transaction_category IS NULL OR transaction_category = 'None' OR channel_category IS NULL OR internal_transfer_status IS NULL)"
        )
        return self._enrich(project_id, where, [])

    def enrich_file(self, project_id: str, source_file_id: str) -> int:
        return self._enrich(project_id, "source_file_id = ?", [source_file_id])

    def enrich_transaction(self, project_id: str, transaction_id: str) -> int:
        return self._enrich(project_id, "transaction_id = ?", [transaction_id])

    def _enrich(self, project_id: str, extra_where: str, extra_params: list) -> int:
        ownership = self._ownership(project_id)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT transaction_id, transaction_date, income_amount, expense_amount,
                       transaction_summary, transaction_channel, counterparty_name,
                       counterparty_account, counterparty_bank, original_fields_json,
                       source_rule_code, destination_rule_code, fund_nature, fund_use_nature,
                       account_number, account_name
                FROM transactions WHERE project_id = ? AND {extra_where}
                """,
                [project_id, *extra_params],
            ).fetchall()
            updates = []
            for row in rows:
                raw = self._mapped_fields(self._raw_fields(row[9]))
                weekday, day_type = transaction_day_labels(str(row[1]) if row[1] else None)
                original_name = raw.get("counterparty_name") or row[6]
                original_account = raw.get("counterparty_account") or raw.get("counterparty_card_number") or row[7]
                original_bank = raw.get("counterparty_bank") or row[8]
                category = self._transaction_category(float(row[2] or 0), row[12], row[13], row[4])
                channel = self._channel_category(row[5], row[4], row[6])
                internal_status, internal_reason, internal_confidence = self._internal_transfer(
                    row[10], row[11], row[14], row[7], row[15], row[6], ownership,
                )
                updates.append([
                    raw.get("card_number"), raw.get("account_id_number"),
                    raw.get("counterparty_card_number"), raw.get("counterparty_id_number"),
                    self._text(original_name), self._text(original_account), self._text(original_bank),
                    raw.get("transaction_location"), raw.get("terminal_number"),
                    raw.get("ip_address"), raw.get("mac_address"),
                    raw.get("memo1"), raw.get("memo2"), weekday, day_type,
                    category, channel, internal_status, internal_reason, internal_confidence,
                    row[0], project_id,
                ])
            if updates:
                columns = [
                    "card_number", "account_id_number", "counterparty_card_number", "counterparty_id_number",
                    "original_counterparty_name", "original_counterparty_account", "original_counterparty_bank",
                    "transaction_location", "terminal_number", "ip_address", "mac_address", "memo1", "memo2",
                    "weekday_name", "day_type", "transaction_category", "channel_category", "internal_transfer_status",
                    "internal_transfer_reason", "internal_transfer_confidence", "transaction_id", "project_id",
                ]
                preserve_columns = columns[:13]
                assignments = {
                    column: f"COALESCE(NULLIF(t.{column}, ''), u.{column})"
                    for column in preserve_columns
                }
                bulk_update(
                    conn,
                    "transactions",
                    columns,
                    ["transaction_id", "project_id"],
                    updates,
                    assignments=assignments,
                )
        return len(updates)

    @staticmethod
    def _raw_fields(payload) -> dict:
        try:
            value = json.loads(payload or "{}")
            return value if isinstance(value, dict) else {}
        except (TypeError, json.JSONDecodeError):
            return {}

    def _mapped_fields(self, raw: dict) -> dict[str, str | None]:
        mapped: dict[str, str | None] = {}
        for key, value in raw.items():
            if value in (None, ""):
                continue
            for field in self._fields_by_alias.get(normalize_header(key), ()):
                mapped.setdefault(field, self._text(value))
        return mapped

    @staticmethod
    def _text(value) -> str | None:
        text = str(value).strip() if value not in (None, "") else ""
        return text or None

    @staticmethod
    def _transaction_category(income: float, fund_nature, fund_use_nature, summary) -> str:
        classified = str((fund_nature if income > 0 else fund_use_nature) or "").strip()
        if classified and classified not in {"资金收入", "资金支出", "用途待核实", "资金用途待核实"}:
            return classified
        text = str(summary or "")
        rules = (
            (("工资", "薪酬", "劳务"), "工资/劳务"), (("现金", "取现", "存现"), "现金存取"),
            (("贷款", "借款", "还款"), "借贷/还款"), (("理财", "基金", "证券", "保险"), "投资理财"),
            (("货款", "工程", "采购", "服务费"), "经营往来"), (("财政", "专项", "补贴", "集体资金"), "财政/集体资金"),
        )
        for keywords, label in rules:
            if any(word in text for word in keywords):
                return label
        return "其他/待分类"

    @staticmethod
    def _channel_category(channel, summary, counterparty) -> str:
        text = " ".join(str(value or "") for value in (channel, summary, counterparty))
        rules = (
            (("ATM", "自动柜员"), "ATM"), (("柜台", "柜面"), "柜台"),
            (("网银", "网上银行"), "网上银行"), (("手机银行", "掌上银行"), "手机银行"),
            (("财付通", "微信支付", "微信零钱"), "微信/财付通"), (("支付宝", "余额宝"), "支付宝"),
            (("POS", "商户消费"), "POS/商户"), (("现金", "取现", "存现"), "现金"),
        )
        for keywords, label in rules:
            if any(word.lower() in text.lower() for word in keywords):
                return label
        return str(channel).strip() if channel else "其他/未识别"

    @staticmethod
    def _internal_transfer(source_code, destination_code, account=None, counterparty_account=None, account_name=None, counterparty_name=None, ownership=None) -> tuple[str, str, float]:
        ownership = ownership or {}
        account_key = re.sub(r"[\s-]", "", str(account or ""))
        counterparty_key = re.sub(r"[\s-]", "", str(counterparty_account or ""))
        if account_key and counterparty_key and account_key == counterparty_key:
            return "confirmed", "对方账号与本方账号相同，属于本账户内部记账", 0.99
        current_owner = ownership.get(account_key)
        counterparty_owner = ownership.get(counterparty_key)
        if account_key and counterparty_key and account_key != counterparty_key and current_owner and current_owner == counterparty_owner:
            return "confirmed", "本方与对方账号在账户归属库中属于同一主体", 0.99
        codes = {str(source_code or ""), str(destination_code or "")}
        if codes.intersection({"SOURCE_OWN_ACCOUNT", "DESTINATION_OWN_ACCOUNT", "SOURCE_SAME_ACCOUNT"}):
            return "confirmed", "账号及账户归属明确命中本人账户体系", 0.98
        if codes.intersection({"SOURCE_SAME_NAME_ACCOUNT", "DESTINATION_SAME_NAME_ACCOUNT"}):
            return "possible", "仅户名相同，账号归属尚未核实", 0.86
        if account_name and counterparty_name and re.sub(r"\s+", "", str(account_name)) == re.sub(r"\s+", "", str(counterparty_name)):
            return "possible", "本方与对方户名相同，但账号归属尚未形成完整证据", 0.72
        return "external", "未发现本人账户内部划转的可靠依据", 0.0

    @staticmethod
    def _ownership(project_id: str) -> dict[str, str]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                "SELECT account_number, owner_entity_type, owner_entity_id FROM project_accounts WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        return {
            re.sub(r"[\s-]", "", str(row["account_number"] or "")): f"{row['owner_entity_type']}:{row['owner_entity_id']}"
            for row in rows if row["account_number"] and row["owner_entity_id"]
        }


extended_field_service = ExtendedFieldService()
