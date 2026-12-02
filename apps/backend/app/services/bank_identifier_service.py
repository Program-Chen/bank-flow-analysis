import json
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from uuid import uuid4

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection, rows_to_dicts
from app.services.account_identity_service import account_identity_service
from app.services.log_service import write_operation_log


VALID_IDENTIFIER_TYPES = {"account_exact", "card_bin", "bank_code", "account_prefix"}
CARD_TYPE_NAMES = {"DC": "借记卡", "CC": "信用卡", "SCC": "准贷记卡", "PC": "预付费卡"}

# 长名称放在前面，避免“中国人民银行”被错认为“中国银行”。
BANK_ALIASES = (
    ("中国人民银行", "中国人民银行"),
    ("中国农业发展银行", "中国农业发展银行"),
    ("中国进出口银行", "中国进出口银行"),
    ("中国邮政储蓄银行", "中国邮政储蓄银行"),
    ("邮政储蓄银行", "中国邮政储蓄银行"),
    ("中国工商银行", "中国工商银行"),
    ("中国农业银行", "中国农业银行"),
    ("中国建设银行", "中国建设银行"),
    ("中国光大银行", "中国光大银行"),
    ("中国民生银行", "中国民生银行"),
    ("上海浦东发展银行", "上海浦东发展银行"),
    ("浦发银行", "上海浦东发展银行"),
    ("国家开发银行", "国家开发银行"),
    ("中国银行", "中国银行"),
    ("交通银行", "交通银行"),
    ("中信银行", "中信银行"),
    ("华夏银行", "华夏银行"),
    ("广发银行", "广发银行"),
    ("广东发展银行", "广发银行"),
    ("平安银行", "平安银行"),
    ("招商银行", "招商银行"),
    ("兴业银行", "兴业银行"),
    ("恒丰银行", "恒丰银行"),
    ("浙商银行", "浙商银行"),
    ("渤海银行", "渤海银行"),
    ("贵阳农村商业银行", "贵阳农村商业银行"),
    ("贵阳农商银行", "贵阳农村商业银行"),
    ("贵州银行", "贵州银行"),
    ("贵阳银行", "贵阳银行"),
    ("农村商业银行", "农村商业银行"),
    ("农村信用合作联社", "农村信用合作联社"),
)


def normalize_identifier(value: str | None) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(value or "")).upper()


def canonicalize_bank_name(value: str | None) -> tuple[str | None, str | None]:
    raw = re.sub(r"\s+", "", str(value or "")).strip("-_/ ")
    if not raw:
        return None, None
    for alias, canonical in BANK_ALIASES:
        if alias in raw:
            branch = raw if raw != canonical and any(word in raw for word in ("分行", "支行", "营业部", "分理处", "储蓄所")) else None
            return canonical, branch
    # 地方银行、农信社不在别名库中时，保留材料原文，不自作主张缩写。
    return raw, None


def is_valid_bank_name(value: str | None) -> bool:
    text = re.sub(r"\s+", "", str(value or ""))
    if not text or any(word in text for word in ("支付宝", "财付通", "微信", "银联", "网联")):
        return False
    return any(word in text for word in ("银行", "信用社", "联社", "农信", "信合", "财务公司"))


def is_valid_exact_account(value: str | None) -> bool:
    identifier = normalize_identifier(value)
    if len(identifier) < 8 or len(set(identifier)) <= 1:
        return False
    return identifier not in {"00000000", "99999999", "12345678", "88888888"}


class BankIdentifierService:
    def __init__(self) -> None:
        self._entries: dict[tuple[str, str], list[dict]] | None = None

    def reload(self) -> None:
        self._entries = None

    def _active_entries(self) -> dict[tuple[str, str], list[dict]]:
        if self._entries is None:
            entries = defaultdict(list)
            try:
                with get_sqlite_connection() as conn:
                    rows = conn.execute(
                        "SELECT * FROM bank_identifier_entries WHERE status = 'active' "
                        "ORDER BY LENGTH(identifier_value) DESC, confidence DESC"
                    )
                    for row in rows:
                        entries[(row["identifier_type"], row["identifier_value"])].append(dict(row))
            except sqlite3.OperationalError as exc:
                if "no such table" not in str(exc).lower():
                    raise
                # 独立解析器和旧版数据升级期间可能尚未运行迁移，不应阻断流水解析。
            self._entries = entries
        return self._entries

    def _prefix_matches(self, kind: str, number: str) -> list[dict]:
        entries = self._active_entries()
        return [item for length in range(len(number), 0, -1) for item in entries.get((kind, number[:length]), ())]

    @staticmethod
    def _result(*, status: str = "unrecognized", bank_name: str | None = None,
                branch_name: str | None = None, confidence: float = 0,
                source_type: str | None = None, basis: str = "暂无可靠识别依据",
                candidates: list[dict] | None = None) -> dict:
        display_name = branch_name or bank_name
        return {
            "status": status,
            "bank_name": bank_name,
            "branch_name": branch_name,
            "display_name": display_name,
            "confidence": round(float(confidence or 0), 4),
            "source_type": source_type,
            "basis": basis,
            "candidates": candidates or [],
            **BankIdentifierService._card_details({}),
        }

    @staticmethod
    def _card_details(entry: dict) -> dict:
        card_type = entry.get("card_type") or None
        return {
            "bank_short_code": entry.get("bank_short_code") or None,
            "card_type": card_type,
            "card_type_name": CARD_TYPE_NAMES.get(card_type),
            "card_bin": entry.get("identifier_value"),
            "card_number_length": entry.get("card_number_length") or None,
        }

    def _recognize_card(self, card_number: str | None) -> dict | None:
        card = re.sub(r"[\s-]", "", str(card_number or ""))
        if not re.fullmatch(r"[1-9][0-9]{14,18}", card):
            return None
        matches = [item for item in self._prefix_matches("card_bin", card)
                   if item.get("card_number_length", 0) in (0, len(card))]
        if not matches:
            return None

        prefix = matches[0]["identifier_value"]
        matches = [item for item in matches if item["identifier_value"] == prefix]
        matches = [item for item in matches if item["source_type"] == "manual"] or matches
        matches = [item for item in matches if item.get("card_number_length") == len(card)] or matches

        result = self._from_matches(matches, "银行卡号命中了已收录的 BIN，可识别发卡机构，具体支行仍需材料核对")
        details = [self._card_details(item) for item in matches]
        result["candidates"] = [
            {"bank_name": item["bank_name"], "branch_name": item["branch_name"] or None,
             "confidence": item["confidence"], "evidence_count": item["evidence_count"], **detail}
            for item, detail in zip(matches, details)
        ]
        if result["status"] == "recognized":
            result.update({field: value for field, value in details[0].items()
                           if all(detail[field] == value for detail in details)})
        return result

    @staticmethod
    def _with_card_details(result: dict, card: dict | None) -> dict:
        if card and result["status"] == card["status"] == "recognized" and result["bank_name"] == card["bank_name"]:
            for field in BankIdentifierService._card_details({}):
                result[field] = card[field]
        return result

    def recognize(self, *, account_number: str | None = None, card_number: str | None = None,
                  bank_code: str | None = None, explicit_bank_name: str | None = None,
                  fallback_bank_name: str | None = None, account_name: str | None = None) -> dict:
        if not card_number and account_identity_service.infer_account_type("", account_name)["code"] != "corporate_settlement":
            card_number_for_bin = account_number
        else:
            card_number_for_bin = card_number
        card = self._recognize_card(card_number_for_bin)
        if explicit_bank_name and str(explicit_bank_name).strip():
            bank, branch = canonicalize_bank_name(explicit_bank_name)
            result = self._result(
                status="recognized", bank_name=bank, branch_name=branch, confidence=1,
                source_type="explicit_field", basis="银行流水原文明确提供了开户行信息",
            )
            return self._with_card_details(result, card)

        normalized_code = normalize_identifier(bank_code)
        if normalized_code:
            matches = self._prefix_matches("bank_code", normalized_code)
            if matches:
                result = self._from_matches(matches, "开户行号命中了支付系统银行机构代码")
                return self._with_card_details(result, card)

        numbers = []
        for value in (account_number, card_number):
            normalized = normalize_identifier(value)
            if normalized and normalized not in numbers:
                numbers.append(normalized)
        for number in numbers:
            exact = self._active_entries().get(("account_exact", number))
            if exact:
                result = self._from_matches(exact, "该账号在已导入材料或人工核对记录中已有明确开户行")
                return self._with_card_details(result, card)

        if card:
            return card

        # 账号前缀不是通用国家标准，只允许命中人工明确维护的前缀规则。
        for number in numbers:
            matches = self._prefix_matches("account_prefix", number)
            if matches:
                return self._from_matches(matches, "账号命中了本机人工维护的银行前缀规则")

        if fallback_bank_name and str(fallback_bank_name).strip():
            bank, branch = canonicalize_bank_name(fallback_bank_name)
            return self._result(
                status="recognized", bank_name=bank, branch_name=branch, confidence=0.88,
                source_type="file_or_template", basis="流水文件名或已匹配模板提供了银行信息",
            )
        return self._result()

    def _from_matches(self, matches: list[dict], basis: str) -> dict:
        # 同一值如果指向两家不同机构，必须停止自动填写。
        grouped: dict[str, list[dict]] = defaultdict(list)
        for item in matches:
            grouped[item["bank_name"]].append(item)
        candidates = [
            {
                "bank_name": bank,
                "branch_name": max(items, key=lambda item: float(item["confidence"]))["branch_name"] or None,
                "confidence": max(float(item["confidence"]) for item in items),
                "evidence_count": sum(int(item["evidence_count"]) for item in items),
            }
            for bank, items in grouped.items()
        ]
        if len(candidates) > 1:
            return self._result(
                status="ambiguous", basis=f"{basis}，但已有记录存在冲突，请人工核对",
                candidates=sorted(candidates, key=lambda item: item["confidence"], reverse=True),
            )
        best = max(matches, key=lambda item: (len(item["identifier_value"]), float(item["confidence"])))
        return self._result(
            status="recognized", bank_name=best["bank_name"], branch_name=best["branch_name"] or None,
            confidence=best["confidence"], source_type=best["source_type"], basis=basis,
            candidates=candidates,
        )

    def list_entries(self, *, identifier_type: str | None = None, status: str | None = None,
                     keyword: str | None = None, page: int = 1, page_size: int = 50) -> dict:
        clauses, params = [], []
        if identifier_type:
            clauses.append("identifier_type = ?")
            params.append(identifier_type)
        if status:
            clauses.append("status = ?")
            params.append(status)
        if keyword:
            clauses.append("(identifier_value LIKE ? OR bank_name LIKE ? OR branch_name LIKE ? OR bank_short_code LIKE ?)")
            params.extend([f"%{keyword}%"] * 4)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        page, page_size = max(1, page), min(200, max(20, page_size))
        with get_sqlite_connection() as conn:
            total = int(conn.execute(f"SELECT COUNT(*) FROM bank_identifier_entries{where}", params).fetchone()[0])
            rows = rows_to_dicts(conn.execute(
                f"SELECT * FROM bank_identifier_entries{where} "
                "ORDER BY CASE source_type WHEN 'manual' THEN 0 WHEN 'learned' THEN 1 ELSE 2 END, "
                "updated_at DESC, identifier_type, identifier_value, card_number_length, id LIMIT ? OFFSET ?",
                [*params, page_size, (page - 1) * page_size],
            ).fetchall())
            count_rows = conn.execute(
                "SELECT identifier_type, COUNT(*) FROM bank_identifier_entries GROUP BY identifier_type"
            ).fetchall()
            status_rows = conn.execute(
                "SELECT status, COUNT(*) FROM bank_identifier_entries GROUP BY status"
            ).fetchall()
        counts = {key: int(value) for key, value in [*count_rows, *status_rows]}
        return {"items": rows, "total": total, "page": page, "page_size": page_size, "counts": counts}

    def save_entry(self, payload: dict, entry_id: str | None = None) -> dict:
        identifier_type = str(payload.get("identifier_type") or "").strip()
        if identifier_type not in VALID_IDENTIFIER_TYPES:
            raise ValueError("不支持的识别规则类型")
        identifier_value = normalize_identifier(payload.get("identifier_value"))
        if not identifier_value:
            raise ValueError("请填写有效识别值")
        bank_name, inferred_branch = canonicalize_bank_name(payload.get("bank_name"))
        if not bank_name:
            raise ValueError("请填写银行机构名称")
        branch_name = str(payload.get("branch_name") or inferred_branch or "").strip()
        bank_short_code = str(payload.get("bank_short_code") or "").strip().upper()
        card_type = str(payload.get("card_type") or "").strip().upper()
        card_number_length = payload.get("card_number_length") or 0
        if bank_short_code and not re.fullmatch(r"[A-Z0-9]+", bank_short_code):
            raise ValueError("银行简称代码只能包含英文字母和数字")
        if card_type and card_type not in CARD_TYPE_NAMES:
            raise ValueError("不支持的银行卡种")
        if card_number_length and not 15 <= card_number_length <= 19:
            raise ValueError("卡号长度须为 15 至 19 位")
        if identifier_type != "card_bin":
            bank_short_code, card_type, card_number_length = "", "", 0
        confidence = min(1, max(0.5, float(payload.get("confidence") or 0.9)))
        status = str(payload.get("status") or "active")
        if status not in {"active", "disabled"}:
            raise ValueError("规则状态不正确")
        entry_id = entry_id or str(uuid4())
        with get_sqlite_connection() as conn:
            existing = conn.execute("SELECT id, source_type FROM bank_identifier_entries WHERE id = ?", (entry_id,)).fetchone()
            if existing:
                conn.execute(
                    """UPDATE bank_identifier_entries SET identifier_type=?, identifier_value=?, bank_name=?,
                       branch_name=?, confidence=?, status=?, notes=?, bank_short_code=?, card_type=?,
                       card_number_length=?, source_type='manual', updated_at=CURRENT_TIMESTAMP
                       WHERE id=?""",
                    (identifier_type, identifier_value, bank_name, branch_name, confidence, status,
                     payload.get("notes"), bank_short_code, card_type, card_number_length, entry_id),
                )
            else:
                conn.execute(
                    """INSERT INTO bank_identifier_entries
                       (id, identifier_type, identifier_value, bank_name, branch_name, confidence,
                        source_type, status, notes, bank_short_code, card_type, card_number_length)
                       VALUES (?, ?, ?, ?, ?, ?, 'manual', ?, ?, ?, ?, ?)""",
                    (entry_id, identifier_type, identifier_value, bank_name, branch_name, confidence,
                     status, payload.get("notes"), bank_short_code, card_type, card_number_length),
                )
            row = dict(conn.execute("SELECT * FROM bank_identifier_entries WHERE id = ?", (entry_id,)).fetchone())
        self.reload()
        write_operation_log(project_id=None, user_id=None, action_type="SAVE_BANK_IDENTIFIER",
                            target_type="bank_identifier", target_id=entry_id,
                            detail={"identifier_type": identifier_type, "bank_name": bank_name})
        return row

    def delete_entry(self, entry_id: str) -> dict:
        with get_sqlite_connection() as conn:
            row = conn.execute("SELECT * FROM bank_identifier_entries WHERE id = ?", (entry_id,)).fetchone()
            if not row:
                raise ValueError("识别规则不存在")
            if row["source_type"] == "system_seed":
                conn.execute("UPDATE bank_identifier_entries SET status='disabled', updated_at=CURRENT_TIMESTAMP WHERE id=?", (entry_id,))
                action = "disabled"
            else:
                conn.execute("DELETE FROM bank_identifier_entries WHERE id = ?", (entry_id,))
                action = "deleted"
        self.reload()
        write_operation_log(project_id=None, user_id=None, action_type="DELETE_BANK_IDENTIFIER",
                            target_type="bank_identifier", target_id=entry_id, detail={"action": action})
        return {"id": entry_id, "action": action}

    def _learn_exact(self, *, number: str | None, bank_value: str | None, project_id: str | None,
                     source_file_id: str | None, source_type: str = "learned") -> int:
        identifier = normalize_identifier(number)
        bank, branch = canonicalize_bank_name(bank_value)
        if not is_valid_exact_account(identifier) or not bank or not is_valid_bank_name(bank_value):
            return 0
        with get_sqlite_connection() as conn:
            existing = conn.execute(
                """SELECT id FROM bank_identifier_entries WHERE identifier_type='account_exact'
                   AND identifier_value=? AND bank_name=? AND branch_name=?""",
                (identifier, bank, branch or ""),
            ).fetchone()
            if existing:
                conn.execute(
                    """UPDATE bank_identifier_entries SET evidence_count=evidence_count+1,
                       source_project_id=COALESCE(?, source_project_id), source_file_id=COALESCE(?, source_file_id),
                       last_seen_at=CURRENT_TIMESTAMP, updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                    (project_id, source_file_id, existing["id"]),
                )
                return 0
            conn.execute(
                """INSERT INTO bank_identifier_entries
                   (id, identifier_type, identifier_value, bank_name, branch_name, confidence, source_type,
                    source_project_id, source_file_id, evidence_count, status, notes)
                   VALUES (?, 'account_exact', ?, ?, ?, 0.98, ?, ?, ?, 1, 'active', ?)""",
                (str(uuid4()), identifier, bank, branch or "", source_type, project_id, source_file_id,
                 "从已导入且明确标注开户行的流水中学习"),
            )
        return 1

    def learn_from_transactions(self, source_file: dict, transactions: list) -> int:
        learned = 0
        project_id, source_file_id = source_file.get("project_id"), source_file.get("id")
        file_bank = source_file.get("detected_bank_name")
        seen: set[tuple[str, str]] = set()
        for tx in transactions:
            recognition = tx.normalized_fields.get("bank_recognition")
            own_bank = tx.original_fields.get((tx.normalized_fields.get("header_mapping") or {}).get("bank_name")) or file_bank
            if not own_bank and (not recognition or recognition.get("source_type") == "file_or_template"):
                own_bank = tx.bank_name
            own_number = tx.card_number or tx.account_number
            if own_bank and own_number and (normalize_identifier(own_number), str(own_bank)) not in seen:
                learned += self._learn_exact(number=own_number, bank_value=own_bank, project_id=project_id, source_file_id=source_file_id)
                seen.add((normalize_identifier(own_number), str(own_bank)))
            # 对方开户行必须来自原始流水明文，不得从本次算法结果反向学习。
            if tx.original_counterparty_bank and tx.counterparty_account:
                key = (normalize_identifier(tx.counterparty_account), str(tx.original_counterparty_bank))
                if key not in seen:
                    learned += self._learn_exact(number=tx.counterparty_account, bank_value=tx.original_counterparty_bank,
                                                 project_id=project_id, source_file_id=source_file_id)
                    seen.add(key)
        self.reload()
        return learned

    def cleanup_invalid_learned_entries(self) -> int:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """SELECT id, identifier_value, bank_name FROM bank_identifier_entries
                   WHERE identifier_type='account_exact' AND source_type IN ('learned', 'historical_import')"""
            ).fetchall()
            invalid_ids = [row["id"] for row in rows
                           if not is_valid_exact_account(row["identifier_value"]) or not is_valid_bank_name(row["bank_name"])]
            if invalid_ids:
                conn.executemany("DELETE FROM bank_identifier_entries WHERE id=?", [(entry_id,) for entry_id in invalid_ids])
        if invalid_ids:
            self.reload()
        return len(invalid_ids)

    def bootstrap_from_existing_data(self) -> int:
        marker = "bank_identifier_bootstrap_v1"
        with get_sqlite_connection() as conn:
            if conn.execute("SELECT 1 FROM app_settings WHERE setting_key=?", (marker,)).fetchone():
                return 0
        learned = 0
        with get_duckdb_connection() as conn:
            own_rows = conn.execute(
                """SELECT DISTINCT project_id, source_file_id, COALESCE(NULLIF(card_number,''), account_number), bank_name
                   FROM transactions WHERE COALESCE(NULLIF(card_number,''), account_number) IS NOT NULL
                   AND bank_name IS NOT NULL AND TRIM(bank_name) <> ''
                   AND COALESCE(json_extract_string(TRY_CAST(normalized_fields_json AS JSON),
                       '$.bank_recognition.source_type'), '') IN ('', 'explicit_field', 'file_or_template')"""
            ).fetchall()
            counterparty_rows = conn.execute(
                """SELECT DISTINCT project_id, source_file_id, COALESCE(NULLIF(counterparty_card_number,''), counterparty_account), original_counterparty_bank
                   FROM transactions WHERE COALESCE(NULLIF(counterparty_card_number,''), counterparty_account) IS NOT NULL
                   AND original_counterparty_bank IS NOT NULL AND TRIM(original_counterparty_bank) <> ''"""
            ).fetchall()
        for project_id, source_file_id, number, bank in [*own_rows, *counterparty_rows]:
            learned += self._learn_exact(number=number, bank_value=bank, project_id=project_id,
                                         source_file_id=source_file_id, source_type="historical_import")
        with get_sqlite_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO app_settings(setting_key, setting_value_json, updated_at) VALUES (?, ?, CURRENT_TIMESTAMP)",
                (marker, json.dumps({"completed_at": datetime.now(timezone.utc).isoformat(), "learned": learned})),
            )
        self.reload()
        return learned

    def apply_to_existing(self, project_id: str | None = None) -> dict:
        where = "WHERE project_id = ?" if project_id else ""
        params = [project_id] if project_id else []
        own_updates, counterparty_updates, ambiguous = [], [], 0
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT DISTINCT account_number, card_number, bank_name, account_name FROM transactions {where}
                    ORDER BY account_number""", params,
            ).fetchall()
            for account, card, current_bank, name in rows:
                result = self.recognize(account_number=account, card_number=card,
                                        explicit_bank_name=current_bank if current_bank else None, account_name=name)
                if result["status"] == "ambiguous":
                    ambiguous += 1
                elif not current_bank and result["status"] == "recognized":
                    own_updates.append((result["display_name"], account, card, name))
            cp_rows = conn.execute(
                f"""SELECT DISTINCT counterparty_account, counterparty_card_number, counterparty_bank,
                    counterparty_bank_code, original_counterparty_bank, counterparty_name FROM transactions {where}
                    ORDER BY counterparty_account""", params,
            ).fetchall()
            for account, card, current_bank, code, original_bank, name in cp_rows:
                result = self.recognize(account_number=account, card_number=card, bank_code=code,
                                        explicit_bank_name=original_bank, account_name=name)
                if result["status"] == "ambiguous":
                    ambiguous += 1
                elif not current_bank and result["status"] == "recognized":
                    counterparty_updates.append((result["display_name"], account, card, code, original_bank, name))
            project_filter = " AND project_id = ?" if project_id else ""
            for values in own_updates:
                conn.execute(
                    f"""UPDATE transactions SET bank_name=?
                        WHERE account_number IS NOT DISTINCT FROM ? AND card_number IS NOT DISTINCT FROM ?
                          AND account_name IS NOT DISTINCT FROM ? AND COALESCE(TRIM(bank_name), '') = ''{project_filter}""",
                    [*values, *params],
                )
            for values in counterparty_updates:
                conn.execute(
                    f"""UPDATE transactions SET counterparty_bank=?
                        WHERE counterparty_account IS NOT DISTINCT FROM ? AND counterparty_card_number IS NOT DISTINCT FROM ?
                          AND counterparty_bank_code IS NOT DISTINCT FROM ? AND original_counterparty_bank IS NOT DISTINCT FROM ?
                          AND counterparty_name IS NOT DISTINCT FROM ? AND COALESCE(TRIM(counterparty_bank), '') = ''{project_filter}""",
                    [*values, *params],
                )
        with get_sqlite_connection() as conn:
            account_rows = conn.execute(
                "SELECT id, account_number, card_number, account_name, bank_name FROM project_accounts"
                + (" WHERE project_id=?" if project_id else ""),
                params,
            ).fetchall()
            for row in account_rows:
                if row["bank_name"]:
                    continue
                result = self.recognize(account_number=row["account_number"], card_number=row["card_number"],
                                        account_name=row["account_name"])
                if result["status"] == "recognized":
                    conn.execute("UPDATE project_accounts SET bank_name=? WHERE id=?", (result["display_name"], row["id"]))
        write_operation_log(project_id=project_id, user_id=None, action_type="APPLY_BANK_IDENTIFIER_LIBRARY",
                            target_type="project" if project_id else "system", target_id=project_id,
                            detail={"own_updates": len(own_updates), "counterparty_updates": len(counterparty_updates),
                                    "ambiguous": ambiguous})
        return {"own_accounts_updated": len(own_updates), "counterparty_accounts_updated": len(counterparty_updates),
                "ambiguous_accounts": ambiguous}


bank_identifier_service = BankIdentifierService()
