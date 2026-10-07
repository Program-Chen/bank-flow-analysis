import json
import re
import sqlite3
from collections import defaultdict
from datetime import datetime, timezone
from uuid import uuid4

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection, rows_to_dicts
from app.services.log_service import write_operation_log


VALID_IDENTIFIER_TYPES = {"account_exact", "card_bin", "bank_code", "account_prefix"}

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
    ("浦发银行", "上海浦东发银行"),
    ("国家开发银行", "国家开发银行"),
    ("中国银行", "中国银行"),
    ("交通银行", "交通银行"),
    ("中信银行", "中信银行"),
    ("华夏银行", "华夏银行"),
    ("广发银行", "广发银行"),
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
        self._entries: list[dict] | None = None

    def reload(self) -> None:
        self._entries = None

    def _active_entries(self) -> list[dict]:
        if self._entries is None:
            try:
                with get_sqlite_connection() as conn:
                    self._entries = rows_to_dicts(
                        conn.execute(
                            "SELECT * FROM bank_identifier_entries WHERE status = 'active' "
                            "ORDER BY LENGTH(identifier_value) DESC, confidence DESC"
                        ).fetchall()
                    )
            except sqlite3.OperationalError as exc:
                if "no such table" not in str(exc).lower():
                    raise
                # 独立解析器和旧版数据升级期间可能尚未运行迁移，不应阻断流水解析。
                self._entries = []
        return self._entries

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
        }

    def recognize(self, *, account_number: str | None = None, card_number: str | None = None,
                  bank_code: str | None = None, explicit_bank_name: str | None = None,
                  fallback_bank_name: str | None = None) -> dict:
        if explicit_bank_name and str(explicit_bank_name).strip():
            bank, branch = canonicalize_bank_name(explicit_bank_name)
            return self._result(
                status="recognized", bank_name=bank, branch_name=branch, confidence=1,
                source_type="explicit_field", basis="银行流水原文明确提供了开户行信息",
            )

        normalized_code = normalize_identifier(bank_code)
        if normalized_code:
            matches = [item for item in self._active_entries()
                       if item["identifier_type"] == "bank_code" and normalized_code.startswith(item["identifier_value"])]
            if matches:
                return self._from_matches(matches, "开户行号命中了支付系统银行机构代码")

        numbers = []
        for value in (account_number, card_number):
            normalized = normalize_identifier(value)
            if normalized and normalized not in numbers:
                numbers.append(normalized)
        for number in numbers:
            exact = [item for item in self._active_entries()
                     if item["identifier_type"] == "account_exact" and item["identifier_value"] == number]
            if exact:
                return self._from_matches(exact, "该账号在已导入材料或人工核对记录中已有明确开户行")

        card = normalize_identifier(card_number or account_number)
        if card.isdigit() and 16 <= len(card) <= 19:
            matches = [item for item in self._active_entries()
                       if item["identifier_type"] == "card_bin" and card.startswith(item["identifier_value"])]
            if matches:
                return self._from_matches(matches, "银行卡号命中了已收录的 BIN，可识别发卡机构，具体支行仍需材料核对")

        # 账号前缀不是通用国家标准，只允许命中人工明确维护的前缀规则。
        for number in numbers:
            matches = [item for item in self._active_entries()
                       if item["identifier_type"] == "account_prefix" and number.startswith(item["identifier_value"])]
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
            clauses.append("(identifier_value LIKE ? OR bank_name LIKE ? OR branch_name LIKE ?)")
            params.extend([f"%{keyword}%"] * 3)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        page, page_size = max(1, page), min(200, max(20, page_size))
        with get_sqlite_connection() as conn:
            total = int(conn.execute(f"SELECT COUNT(*) FROM bank_identifier_entries{where}", params).fetchone()[0])
            rows = rows_to_dicts(conn.execute(
                f"SELECT * FROM bank_identifier_entries{where} "
                "ORDER BY CASE source_type WHEN 'manual' THEN 0 WHEN 'learned' THEN 1 ELSE 2 END, "
                "updated_at DESC, identifier_type, identifier_value LIMIT ? OFFSET ?",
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
                       branch_name=?, confidence=?, status=?, notes=?, source_type='manual', updated_at=CURRENT_TIMESTAMP
                       WHERE id=?""",
                    (identifier_type, identifier_value, bank_name, branch_name, confidence, status,
                     payload.get("notes"), entry_id),
                )
            else:
                conn.execute(
                    """INSERT INTO bank_identifier_entries
                       (id, identifier_type, identifier_value, bank_name, branch_name, confidence,
                        source_type, status, notes) VALUES (?, ?, ?, ?, ?, ?, 'manual', ?, ?)""",
                    (entry_id, identifier_type, identifier_value, bank_name, branch_name, confidence,
                     status, payload.get("notes")),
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
            own_bank = tx.original_fields.get((tx.normalized_fields.get("header_mapping") or {}).get("bank_name")) or file_bank or tx.bank_name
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
                   AND bank_name IS NOT NULL AND TRIM(bank_name) <> ''"""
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
                f"""SELECT DISTINCT account_number, card_number, bank_name FROM transactions {where}
                    ORDER BY account_number""", params,
            ).fetchall()
            for account, card, current_bank in rows:
                result = self.recognize(account_number=account, card_number=card,
                                        explicit_bank_name=current_bank if current_bank else None)
                if result["status"] == "ambiguous":
                    ambiguous += 1
                elif not current_bank and result["status"] == "recognized":
                    own_updates.append((result["display_name"], account))
            cp_rows = conn.execute(
                f"""SELECT DISTINCT counterparty_account, counterparty_card_number, counterparty_bank,
                    counterparty_bank_code, original_counterparty_bank FROM transactions {where}
                    ORDER BY counterparty_account""", params,
            ).fetchall()
            for account, card, current_bank, code, original_bank in cp_rows:
                result = self.recognize(account_number=account, card_number=card, bank_code=code,
                                        explicit_bank_name=original_bank)
                if result["status"] == "ambiguous":
                    ambiguous += 1
                elif not current_bank and result["status"] == "recognized":
                    counterparty_updates.append((result["display_name"], account))
            project_filter = " AND project_id = ?" if project_id else ""
            for bank, account in own_updates:
                conn.execute(f"UPDATE transactions SET bank_name=? WHERE account_number=?{project_filter}",
                             [bank, account, *([project_id] if project_id else [])])
            for bank, account in counterparty_updates:
                conn.execute(f"UPDATE transactions SET counterparty_bank=? WHERE counterparty_account=?{project_filter}",
                             [bank, account, *([project_id] if project_id else [])])
        with get_sqlite_connection() as conn:
            account_rows = conn.execute(
                "SELECT id, account_number, bank_name FROM project_accounts" + (" WHERE project_id=?" if project_id else ""),
                params,
            ).fetchall()
            for row in account_rows:
                if row["bank_name"]:
                    continue
                result = self.recognize(account_number=row["account_number"])
                if result["status"] == "recognized":
                    conn.execute("UPDATE project_accounts SET bank_name=? WHERE id=?", (result["display_name"], row["id"]))
        write_operation_log(project_id=project_id, user_id=None, action_type="APPLY_BANK_IDENTIFIER_LIBRARY",
                            target_type="project" if project_id else "system", target_id=project_id,
                            detail={"own_updates": len(own_updates), "counterparty_updates": len(counterparty_updates),
                                    "ambiguous": ambiguous})
        return {"own_accounts_updated": len(own_updates), "counterparty_accounts_updated": len(counterparty_updates),
                "ambiguous_accounts": ambiguous}


bank_identifier_service = BankIdentifierService()
