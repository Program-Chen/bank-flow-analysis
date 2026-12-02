import json
import hashlib
from collections import defaultdict
from decimal import Decimal
from uuid import uuid4

from app.db.duckdb import get_duckdb_connection
from app.db.duckdb_bulk import bulk_insert
from app.db.sqlite import get_sqlite_connection
from app.models.transaction import StandardTransaction
from app.services.cleaning_service import infer_debit_credit, normalize_account_number, normalize_name, parse_amount
from app.services.verification_service import verify_balance_continuity
from app.services.account_identity_service import account_identity_service
from app.services.analysis_scope_service import analysis_scope_service
from app.services.bank_identifier_service import bank_identifier_service


def decimal_to_string(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


TRANSACTION_INSERT_COLUMNS = [
    "transaction_id", "project_id", "source_file_id", "source_page", "source_row",
    "account_name", "account_number", "card_number", "account_id_number", "bank_name", "currency", "transaction_date",
    "transaction_time", "posting_date", "income_amount", "expense_amount", "transaction_amount", "debit_credit_flag",
    "transaction_type", "balance", "counterparty_name", "counterparty_account", "counterparty_card_number", "counterparty_id_number",
    "counterparty_bank", "counterparty_bank_code", "original_counterparty_name", "original_counterparty_account", "original_counterparty_bank",
    "transaction_summary", "transaction_channel", "transaction_branch", "voucher_number", "bank_serial_number",
    "transaction_location", "terminal_number", "ip_address", "mac_address", "memo1", "memo2",
    "operator_name", "subject_number", "transaction_code", "weekday_name",
    "day_type", "original_raw_text", "original_fields_json", "normalized_fields_json", "field_confidence_json",
    "extraction_confidence", "verification_status", "manually_modified",
]


class TransactionService:
    editable_fields = {
        "transaction_date",
        "transaction_time",
        "account_name",
        "account_number",
        "bank_name",
        "income_amount",
        "expense_amount",
        "balance",
        "counterparty_name",
        "counterparty_account",
        "counterparty_bank",
        "transaction_summary",
    }

    def replace_file_transactions(self, source_file_id: str, transactions: list[StandardTransaction]) -> dict:
        values = []
        for tx in transactions:
            values.append([
                tx.transaction_id, tx.project_id, tx.source_file_id, tx.source_page, tx.source_row,
                tx.account_name, tx.account_number, tx.card_number,
                tx.account_id_number, tx.bank_name, tx.currency, tx.transaction_date,
                tx.transaction_time, tx.posting_date, decimal_to_string(tx.income_amount),
                decimal_to_string(tx.expense_amount), decimal_to_string(tx.transaction_amount),
                tx.debit_credit_flag, tx.transaction_type, decimal_to_string(tx.balance), tx.counterparty_name,
                tx.counterparty_account, tx.counterparty_card_number,
                tx.counterparty_id_number, tx.counterparty_bank,
                tx.counterparty_bank_code,
                tx.original_counterparty_name, tx.original_counterparty_account,
                tx.original_counterparty_bank, tx.transaction_summary,
                tx.transaction_channel, tx.transaction_branch,
                tx.voucher_number, tx.bank_serial_number,
                tx.transaction_location, tx.terminal_number,
                tx.ip_address, tx.mac_address,
                tx.memo1, tx.memo2,
                tx.operator_name, tx.subject_number,
                tx.transaction_code,
                tx.weekday_name, tx.day_type, tx.original_raw_text,
                json.dumps(tx.original_fields, ensure_ascii=False, default=str),
                json.dumps(tx.normalized_fields, ensure_ascii=False, default=str),
                json.dumps(tx.field_confidence, ensure_ascii=False, default=str),
                tx.extraction_confidence, tx.verification_status, tx.manually_modified,
            ])
        with get_duckdb_connection(transaction=True) as conn:
            project_id = transactions[0].project_id if transactions else None
            if project_id:
                removal = self._remove_source_occurrences(conn, project_id, source_file_id)
            else:
                conn.execute("DELETE FROM transaction_duplicate_evidence WHERE source_file_id = ?", [source_file_id])
                conn.execute("DELETE FROM transactions WHERE source_file_id = ?", [source_file_id])
                removal = {"source_occurrence_count": 0, "promoted_transaction_count": 0, "disappeared_transaction_ids": []}
            if values:
                bulk_insert(conn, "transactions", TRANSACTION_INSERT_COLUMNS, values)
        return removal

    def reconcile_project_duplicates(self, project_id: str) -> dict:
        """跨文件合并同一笔流水；同一文件内的重复外观记录按出现次数保留。"""
        select_columns = ", ".join(TRANSACTION_INSERT_COLUMNS)
        with get_duckdb_connection(transaction=True) as conn:
            rows = conn.execute(
                f"SELECT {select_columns}, created_at FROM transactions WHERE project_id = ?",
                [project_id],
            ).fetchall()
            columns = [item[0] for item in conn.description]
            records = [dict(zip(columns, row)) for row in rows]
            groups: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
            for record in records:
                fingerprint = self._transaction_fingerprint(record)
                if fingerprint:
                    groups[fingerprint][str(record["source_file_id"])].append(record)

            duplicate_count = 0
            affected_files: set[str] = set()
            replacements: dict[str, str] = {}
            for fingerprint, by_file in groups.items():
                if len(by_file) < 2:
                    continue
                for file_rows in by_file.values():
                    file_rows.sort(key=self._source_order_key)
                baseline_file = min(
                    by_file,
                    key=lambda file_id: (-len(by_file[file_id]), self._source_order_key(by_file[file_id][0]), file_id),
                )
                canonical_rows = by_file[baseline_file]
                for file_id, candidate_rows in by_file.items():
                    if file_id == baseline_file:
                        continue
                    for index, duplicate in enumerate(candidate_rows[:len(canonical_rows)]):
                        canonical = canonical_rows[index]
                        self._store_duplicate_evidence(conn, canonical, duplicate, fingerprint)
                        replacements[str(duplicate["transaction_id"])] = str(canonical["transaction_id"])
                        conn.execute(
                            "DELETE FROM transaction_validation_results WHERE transaction_id = ?",
                            [duplicate["transaction_id"]],
                        )
                        conn.execute("DELETE FROM transactions WHERE transaction_id = ?", [duplicate["transaction_id"]])
                        duplicate_count += 1
                        affected_files.add(file_id)

            if replacements:
                self._rewrite_transaction_references(conn, project_id, replacements)
            canonical_count = conn.execute(
                "SELECT COUNT(*) FROM transactions WHERE project_id = ?", [project_id]
            ).fetchone()[0]
        return {
            "duplicate_count": duplicate_count,
            "canonical_transaction_count": int(canonical_count),
            "affected_source_file_ids": sorted(affected_files),
        }

    def delete_file_transactions(self, project_id: str, source_file_id: str) -> dict:
        """移除单个导入文件的派生流水与依赖分析数据，原始材料仍由导入服务归档。"""
        with get_duckdb_connection(transaction=True) as conn:
            removal = self._remove_source_occurrences(conn, project_id, source_file_id)
            transaction_ids = removal["disappeared_transaction_ids"]
            if removal["source_occurrence_count"] == 0:
                return {"transaction_count": 0, "risk_count": 0}

            risk_rows = conn.execute(
                "SELECT id, involved_transactions_json FROM risk_clues WHERE project_id = ?",
                [project_id],
            ).fetchall()
            deleted_set = set(transaction_ids)
            risk_ids = []
            for risk_id, involved_json in risk_rows:
                try:
                    involved_ids = set(json.loads(involved_json or "[]"))
                except (TypeError, json.JSONDecodeError):
                    involved_ids = set()
                if deleted_set.intersection(involved_ids):
                    risk_ids.append(risk_id)

            if transaction_ids:
                placeholders = ", ".join("?" for _ in transaction_ids)
                conn.execute(
                    f"DELETE FROM transaction_validation_results WHERE transaction_id IN ({placeholders})",
                    transaction_ids,
                )
            if risk_ids:
                placeholders = ", ".join("?" for _ in risk_ids)
                conn.execute(f"DELETE FROM risk_clues WHERE id IN ({placeholders})", risk_ids)
        return {
            "transaction_count": removal["source_occurrence_count"],
            "promoted_transaction_count": removal["promoted_transaction_count"],
            "risk_count": len(risk_ids),
        }

    @staticmethod
    def _source_order_key(record: dict) -> tuple:
        return (
            str(record.get("created_at") or ""),
            int(record.get("source_page") or 0),
            int(record.get("source_row") or 0),
            str(record.get("transaction_id") or ""),
        )

    @staticmethod
    def _normalized_time(value: object) -> str:
        text = str(value or "").strip()
        if not text:
            return ""
        digits = "".join(character for character in text if character.isdigit())
        return digits[:6].ljust(6, "0") if digits else text

    @staticmethod
    def _amount_key(value: object) -> str:
        try:
            return f"{Decimal(str(value or 0)).quantize(Decimal('0.01')):.2f}"
        except (ValueError, TypeError, ArithmeticError):
            return "0.00"

    def _transaction_fingerprint(self, record: dict) -> str | None:
        account = account_identity_service.canonical_number(
            record.get("account_number"), record.get("card_number")
        )
        date = str(record.get("transaction_date") or "")[:10]
        income = self._amount_key(record.get("income_amount"))
        expense = self._amount_key(record.get("expense_amount"))
        if not account or not date or (income == "0.00" and expense == "0.00"):
            return None
        direction = "income" if income != "0.00" else "expense"
        amount = income if direction == "income" else expense
        time = self._normalized_time(record.get("transaction_time"))
        balance = "" if record.get("balance") is None else self._amount_key(record.get("balance"))
        serial = normalize_account_number(record.get("bank_serial_number"))
        voucher = normalize_account_number(record.get("voucher_number"))
        counterparty = account_identity_service.canonical_number(
            record.get("counterparty_account"), record.get("counterparty_card_number")
        )
        if not time and not (serial or voucher or counterparty):
            return None
        if time and not balance and not (serial or voucher or counterparty):
            return None
        identity_tail = ""
        if not time:
            identity_tail = serial or voucher or counterparty
        raw = "|".join((account, date, time, direction, amount, balance, identity_tail))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def _payload(record: dict) -> dict:
        return {column: record.get(column) for column in TRANSACTION_INSERT_COLUMNS}

    def _store_duplicate_evidence(
        self,
        conn,
        canonical: dict,
        duplicate: dict,
        fingerprint: str,
    ) -> None:
        conn.execute(
            """INSERT INTO transaction_duplicate_evidence
               (evidence_id, project_id, canonical_transaction_id, source_transaction_id,
                source_file_id, source_page, source_row, transaction_fingerprint,
                match_basis, match_confidence, transaction_payload_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                str(uuid4()), duplicate["project_id"], canonical["transaction_id"], duplicate["transaction_id"],
                duplicate["source_file_id"], duplicate.get("source_page"), duplicate.get("source_row"), fingerprint,
                "本方账户、日期时间、收支方向、金额及余额一致", 0.995,
                json.dumps(self._payload(duplicate), ensure_ascii=False, default=str),
            ],
        )
        conn.execute(
            """UPDATE transaction_duplicate_evidence
               SET canonical_transaction_id = ?
               WHERE project_id = ? AND canonical_transaction_id = ?""",
            [canonical["transaction_id"], duplicate["project_id"], duplicate["transaction_id"]],
        )

    @staticmethod
    def _rewrite_transaction_references(conn, project_id: str, replacements: dict[str, str]) -> None:
        rows = conn.execute(
            "SELECT id, involved_transactions_json FROM risk_clues WHERE project_id = ?",
            [project_id],
        ).fetchall()
        for risk_id, raw_ids in rows:
            try:
                transaction_ids = json.loads(raw_ids or "[]")
            except (TypeError, json.JSONDecodeError):
                continue
            if not isinstance(transaction_ids, list) or any(not isinstance(item, str) for item in transaction_ids):
                continue
            rewritten = list(dict.fromkeys(replacements.get(item, item) for item in transaction_ids))
            if rewritten != transaction_ids:
                conn.execute(
                    "UPDATE risk_clues SET involved_transactions_json = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    [json.dumps(rewritten, ensure_ascii=False), risk_id],
                )

    def _remove_source_occurrences(self, conn, project_id: str, source_file_id: str) -> dict:
        select_columns = ", ".join(TRANSACTION_INSERT_COLUMNS)
        rows = conn.execute(
            f"SELECT {select_columns} FROM transactions WHERE project_id = ? AND source_file_id = ?",
            [project_id, source_file_id],
        ).fetchall()
        columns = [item[0] for item in conn.description]
        canonical_rows = [dict(zip(columns, row)) for row in rows]
        evidence_count = conn.execute(
            "SELECT COUNT(*) FROM transaction_duplicate_evidence WHERE project_id = ? AND source_file_id = ?",
            [project_id, source_file_id],
        ).fetchone()[0]
        disappeared: list[str] = []
        promoted_count = 0
        for canonical in canonical_rows:
            transaction_id = str(canonical["transaction_id"])
            candidate = conn.execute(
                """SELECT evidence_id, transaction_payload_json
                   FROM transaction_duplicate_evidence
                   WHERE project_id = ? AND canonical_transaction_id = ? AND source_file_id <> ?
                   ORDER BY created_at, source_file_id, source_page, source_row
                   LIMIT 1""",
                [project_id, transaction_id, source_file_id],
            ).fetchone()
            conn.execute("DELETE FROM transactions WHERE transaction_id = ?", [transaction_id])
            if not candidate:
                disappeared.append(transaction_id)
                continue
            try:
                payload = json.loads(candidate[1])
            except (TypeError, json.JSONDecodeError):
                disappeared.append(transaction_id)
                conn.execute("DELETE FROM transaction_duplicate_evidence WHERE evidence_id = ?", [candidate[0]])
                continue
            payload["transaction_id"] = transaction_id
            payload["project_id"] = project_id
            payload["verification_status"] = canonical.get("verification_status") or payload.get("verification_status")
            payload["manually_modified"] = bool(canonical.get("manually_modified") or payload.get("manually_modified"))
            bulk_insert(
                conn,
                "transactions",
                TRANSACTION_INSERT_COLUMNS,
                [[payload.get(column) for column in TRANSACTION_INSERT_COLUMNS]],
            )
            conn.execute("DELETE FROM transaction_duplicate_evidence WHERE evidence_id = ?", [candidate[0]])
            promoted_count += 1
        conn.execute(
            "DELETE FROM transaction_duplicate_evidence WHERE project_id = ? AND source_file_id = ?",
            [project_id, source_file_id],
        )
        return {
            "source_occurrence_count": len(canonical_rows) + int(evidence_count),
            "promoted_transaction_count": promoted_count,
            "disappeared_transaction_ids": disappeared,
        }

    def list_transactions(
        self,
        project_id: str,
        limit: int = 100,
        source_file_id: str | None = None,
    ) -> list[dict]:
        conditions = ["project_id = ?"]
        params: list[object] = [project_id]
        if source_file_id:
            conditions.append("source_file_id = ?")
            params.append(source_file_id)
        params.append(limit)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT transaction_id, source_file_id, source_page, source_row,
                       account_name, account_number, bank_name, transaction_date,
                       income_amount, expense_amount, balance, counterparty_name,
                       counterparty_account, counterparty_bank, transaction_summary, extraction_confidence,
                       verification_status
                FROM transactions
                WHERE {' AND '.join(conditions)}
                ORDER BY transaction_date DESC NULLS LAST, source_file_id, source_row DESC NULLS LAST, transaction_id
                LIMIT ?
                """,
                params,
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def browse_transactions(
        self,
        project_id: str,
        account_number: str,
        page: int = 1,
        page_size: int = 50,
        keyword: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        direction: str | None = None,
        min_amount: float | None = None,
        max_amount: float | None = None,
        verification_status: str | None = None,
    ) -> dict:
        page = max(page, 1)
        # 浏览以本方账户为边界，同一账号可跨多个原始导入文件汇总展示。
        page_size = min(max(page_size, 20), 50000)
        conditions = ["project_id = ?"]
        params: list = [project_id]
        if account_number == "未识别账户":
            conditions.append("COALESCE(NULLIF(account_number, ''), '未识别账户') = ?")
            params.append(account_number)
        else:
            account_where, account_params = analysis_scope_service.account_condition([account_number])
            conditions.append(account_where)
            params.extend(account_params)
        if start_date:
            conditions.append("transaction_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("transaction_date <= ?")
            params.append(end_date)
        if direction == "income":
            conditions.append("COALESCE(TRY_CAST(income_amount AS DECIMAL(38, 2)), 0) > 0")
        elif direction == "expense":
            conditions.append("COALESCE(TRY_CAST(expense_amount AS DECIMAL(38, 2)), 0) > 0")
        if min_amount is not None:
            conditions.append("GREATEST(COALESCE(TRY_CAST(income_amount AS DECIMAL(38, 2)), 0), COALESCE(TRY_CAST(expense_amount AS DECIMAL(38, 2)), 0)) >= ?")
            params.append(min_amount)
        if max_amount is not None:
            conditions.append("GREATEST(COALESCE(TRY_CAST(income_amount AS DECIMAL(38, 2)), 0), COALESCE(TRY_CAST(expense_amount AS DECIMAL(38, 2)), 0)) <= ?")
            params.append(max_amount)
        if verification_status:
            conditions.append("verification_status = ?")
            params.append(verification_status)
        if keyword:
            conditions.append(
                "(" + " OR ".join(
                    f"LOWER(COALESCE({field}, '')) LIKE LOWER(?)"
                    for field in ("account_name", "account_number", "counterparty_name", "counterparty_account", "counterparty_bank", "transaction_summary", "bank_serial_number", "direct_source_type", "direct_source_subtype", "fund_nature", "source_manual_note", "direct_destination_type", "direct_destination_subtype", "fund_use_nature")
                ) + ")"
            )
            params.extend([f"%{keyword}%"] * 14)
        where = " AND ".join(conditions)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT transaction_id, source_file_id, source_page, source_row,
                       account_name, account_number, card_number, account_id_number, bank_name, transaction_date, transaction_time,
                       income_amount, expense_amount, balance, counterparty_name,
                       counterparty_account, counterparty_card_number, counterparty_id_number, counterparty_bank,
                       original_counterparty_name, original_counterparty_account, original_counterparty_bank,
                       transaction_summary, transaction_channel, transaction_branch,
                       transaction_location, terminal_number, ip_address, mac_address, memo1, memo2,
                       weekday_name, day_type, transaction_category, channel_category,
                       internal_transfer_status, internal_transfer_reason, internal_transfer_confidence,
                       extraction_confidence, verification_status,
                       COALESCE(NULLIF(source_manual_type, ''), direct_source_type) AS direct_source_type,
                       direct_source_subtype, fund_nature, final_source, source_trace_status,
                       source_confidence, source_basis, source_rule_code,
                       source_manual_type, source_manual_note, source_review_status,
                       direct_destination_type, direct_destination_subtype, fund_use_nature,
                       final_destination, destination_trace_status, destination_confidence,
                       destination_basis, destination_rule_code
                FROM transactions
                WHERE {where}
                ORDER BY transaction_date ASC NULLS LAST, transaction_time ASC NULLS LAST,
                         source_file_id, source_row ASC, transaction_id
                LIMIT ? OFFSET ?
                """,
                [*params, page_size, (page - 1) * page_size],
            ).fetchall()
            columns = [item[0] for item in conn.description]
            total = conn.execute(f"SELECT COUNT(*) FROM transactions WHERE {where}", params).fetchone()[0]
            summary_row = conn.execute(
                f"""
                SELECT COALESCE(SUM(TRY_CAST(income_amount AS DECIMAL(38, 2))), 0),
                       COALESCE(SUM(TRY_CAST(expense_amount AS DECIMAL(38, 2))), 0),
                       COUNT(*)
                FROM transactions WHERE {where}
                """,
                params,
            ).fetchone()
        summary = {
            "income": str(summary_row[0]),
            "expense": str(summary_row[1]),
            "net": str(summary_row[0] - summary_row[1]),
            "count": summary_row[2],
        }
        items = [dict(zip(columns, row)) for row in rows]
        self._attach_risk_flags(project_id, items)
        return {"items": items, "total": total, "page": page, "page_size": page_size, "summary": summary}

    @staticmethod
    def _attach_risk_flags(project_id: str, items: list[dict]) -> None:
        transaction_ids = {item["transaction_id"] for item in items}
        if not transaction_ids:
            return
        with get_duckdb_connection() as conn:
            risks = conn.execute(
                "SELECT rule_name, risk_level, involved_transactions_json FROM risk_clues WHERE project_id = ? AND review_status != 'excluded'",
                [project_id],
            ).fetchall()
        rank = {"critical": 4, "high": 3, "medium": 2, "low": 1}
        flags: dict[str, dict] = {}
        for rule_name, risk_level, involved_json in risks:
            try:
                involved = json.loads(involved_json or "[]")
            except (TypeError, json.JSONDecodeError):
                continue
            for transaction_id in transaction_ids.intersection(involved):
                flag = flags.setdefault(transaction_id, {"risk_level": risk_level or "medium", "risk_rules": []})
                if rank.get(risk_level, 0) > rank.get(flag["risk_level"], 0):
                    flag["risk_level"] = risk_level
                if rule_name not in flag["risk_rules"]:
                    flag["risk_rules"].append(rule_name)
        for item in items:
            flag = flags.get(item["transaction_id"], {})
            item["risk_level"] = flag.get("risk_level")
            item["risk_rules"] = flag.get("risk_rules", [])
            item["risk_count"] = len(item["risk_rules"])

    def list_project_accounts(self, project_id: str) -> list[dict]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """SELECT account_number, COALESCE(MAX(account_name), '') AS account_name,
                          COALESCE(MAX(bank_name), '') AS bank_name,
                          COUNT(*) AS transaction_count, MIN(transaction_date) AS start_date,
                          MAX(transaction_date) AS end_date,
                          SUM(COALESCE(income_amount, 0)) AS total_income,
                          SUM(COALESCE(expense_amount, 0)) AS total_expense,
                          COUNT(DISTINCT source_file_id) AS source_file_count,
                          MAX(NULLIF(card_number, '')) AS card_number
                   FROM transactions
                   WHERE project_id = ? AND NULLIF(TRIM(account_number), '') IS NOT NULL
                   GROUP BY account_number
                   ORDER BY transaction_count DESC, account_number""",
                [project_id],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        items = [dict(zip(columns, row)) for row in rows]
        with get_sqlite_connection() as conn:
            metadata_rows = conn.execute(
                """SELECT pa.id AS account_id, pa.account_number, pa.account_type, pa.verification_status,
                          pa.card_number, pa.account_type_confidence, pa.account_type_basis,
                          pa.owner_entity_type, pa.owner_entity_id,
                          COALESCE(pp.person_name, pc.company_name, pa.account_name, '') AS owner_name
                   FROM project_accounts pa
                   LEFT JOIN project_people pp ON pp.id = pa.owner_entity_id AND pa.owner_entity_type = 'person'
                   LEFT JOIN project_companies pc ON pc.id = pa.owner_entity_id AND pa.owner_entity_type = 'company'
                   WHERE pa.project_id = ?""",
                (project_id,),
            ).fetchall()
        metadata = {str(row["account_number"]): dict(row) for row in metadata_rows}
        for item in items:
            meta = metadata.get(str(item["account_number"]), {})
            card_number = item.get("card_number") or meta.get("card_number")
            inferred = account_identity_service.infer_account_type(card_number or item["account_number"], item.get("account_name"))
            if card_number and str(card_number) != str(item["account_number"]):
                inferred = {"code": "bank_account", "label": "银行账号（关联卡号）", "confidence": 0.94, "basis": "原始材料同时提供了银行账号和独立银行卡号"}
            stored_type = meta.get("account_type")
            if stored_type and stored_type != inferred["code"]:
                inferred = {**inferred, "code": stored_type, "label": self._account_type_label(stored_type), "basis": "账户类型已由系统记录或人工确认"}
            bank_recognition = bank_identifier_service.recognize(
                account_number=item["account_number"],
                card_number=card_number,
                explicit_bank_name=item.get("bank_name") or None,
                account_name=item.get("account_name"),
            )
            if not item.get("bank_name") and bank_recognition["status"] == "recognized":
                item["bank_name"] = bank_recognition["display_name"] or ""
            item.update({
                "account_type": inferred["code"],
                "account_type_label": inferred["label"],
                "card_number": card_number,
                "account_type_confidence": meta.get("account_type_confidence") or inferred["confidence"],
                "account_type_basis": meta.get("account_type_basis") or inferred["basis"],
                "owner_name": meta.get("owner_name") or item.get("account_name") or "",
                "ownership_status": meta.get("verification_status") or "pending",
                "owner_entity_type": meta.get("owner_entity_type"),
                "owner_entity_id": meta.get("owner_entity_id"),
                "account_id": meta.get("account_id"),
                "bank_recognition_status": bank_recognition["status"],
                "bank_recognition_confidence": bank_recognition["confidence"],
                "bank_recognition_basis": bank_recognition["basis"],
            })
        return items

    @staticmethod
    def _account_type_label(code: str) -> str:
        return {
            "bank_card": "银行卡号",
            "bank_account": "银行账号/内部账号",
            "corporate_settlement": "对公结算账户",
            "product_account": "存款/理财产品账号",
            "payment_account": "第三方支付账户",
        }.get(code, "账户类型待确认")

    def get_transaction(self, project_id: str, transaction_id: str) -> dict | None:
        with get_duckdb_connection() as conn:
            row = conn.execute(
                """
                SELECT transaction_id, project_id, source_file_id, source_page, source_row,
                       account_name, account_number, card_number, account_id_number, bank_name, currency, transaction_date,
                       transaction_time, posting_date, income_amount, expense_amount,
                       transaction_amount, debit_credit_flag, transaction_type, balance, counterparty_name,
                       counterparty_account, counterparty_card_number, counterparty_id_number, counterparty_bank,
                       counterparty_bank_code,
                       original_counterparty_name, original_counterparty_account, original_counterparty_bank,
                       transaction_summary, transaction_channel, transaction_branch,
                       transaction_location, terminal_number, ip_address, mac_address, memo1, memo2,
                       operator_name, subject_number, transaction_code,
                       weekday_name, day_type, transaction_category, channel_category,
                       internal_transfer_status, internal_transfer_reason, internal_transfer_confidence,
                       original_raw_text, original_fields_json, normalized_fields_json,
                       field_confidence_json, extraction_confidence, verification_status,
                       manually_modified
                FROM transactions
                WHERE project_id = ? AND transaction_id = ?
                """,
                [project_id, transaction_id],
            ).fetchone()
            if not row:
                return None
            columns = [item[0] for item in conn.description]
        return dict(zip(columns, row))

    def get_transaction_evidence(self, project_id: str, transaction_id: str) -> dict | None:
        with get_duckdb_connection() as conn:
            primary = conn.execute(
                """SELECT source_file_id, source_page, source_row,
                          account_name, account_number, card_number, bank_name,
                          counterparty_name, counterparty_account, counterparty_card_number,
                          counterparty_bank, counterparty_bank_code
                   FROM transactions WHERE project_id = ? AND transaction_id = ?""",
                [project_id, transaction_id],
            ).fetchone()
            if not primary:
                return None
            transaction = dict(zip((column[0] for column in conn.description), primary))
            duplicate_rows = conn.execute(
                """SELECT source_file_id, source_page, source_row, match_basis, match_confidence
                   FROM transaction_duplicate_evidence
                   WHERE project_id = ? AND canonical_transaction_id = ?
                   ORDER BY created_at, source_file_id, source_page, source_row""",
                [project_id, transaction_id],
            ).fetchall()
        locations = [{
            "source_file_id": primary[0], "source_page": primary[1], "source_row": primary[2],
            "is_analysis_primary": True, "match_basis": "当前用于统计和分析的主记录", "match_confidence": 1.0,
        }]
        locations.extend({
            "source_file_id": row[0], "source_page": row[1], "source_row": row[2],
            "is_analysis_primary": False, "match_basis": row[3], "match_confidence": row[4],
        } for row in duplicate_rows)
        file_ids = list(dict.fromkeys(str(item["source_file_id"]) for item in locations))
        with get_sqlite_connection() as conn:
            placeholders = ", ".join("?" for _ in file_ids)
            file_rows = conn.execute(
                f"SELECT id, original_filename, import_status FROM source_files WHERE project_id = ? AND id IN ({placeholders})",
                (project_id, *file_ids),
            ).fetchall()
        file_map = {str(row["id"]): dict(row) for row in file_rows}
        for item in locations:
            source = file_map.get(str(item["source_file_id"]), {})
            item["original_filename"] = source.get("original_filename") or str(item["source_file_id"])
            item["source_file_status"] = source.get("import_status")
        bank_recognition = bank_identifier_service.recognize(
            account_number=transaction["account_number"],
            card_number=transaction["card_number"],
            explicit_bank_name=transaction["bank_name"],
            account_name=transaction["account_name"],
        )
        counterparty_bank_recognition = bank_identifier_service.recognize(
            account_number=transaction["counterparty_account"],
            card_number=transaction["counterparty_card_number"],
            explicit_bank_name=transaction["counterparty_bank"],
            bank_code=transaction["counterparty_bank_code"],
            account_name=transaction["counterparty_name"],
        )
        return {
            "transaction_id": transaction_id,
            "analysis_record_count": 1,
            "source_evidence_count": len(locations),
            "duplicate_source_count": len(duplicate_rows),
            "locations": locations,
            "bank_recognition": bank_recognition,
            "counterparty_bank_recognition": counterparty_bank_recognition,
        }

    def update_transaction_fields(self, project_id: str, transaction_id: str, payload: dict) -> dict | None:
        current = self.get_transaction(project_id, transaction_id)
        if not current:
            return None

        updates = {key: value for key, value in payload.items() if key in self.editable_fields}
        if not updates:
            return current

        income = parse_amount(updates.get("income_amount", current.get("income_amount")))
        expense = parse_amount(updates.get("expense_amount", current.get("expense_amount")))
        if income < 0 and expense == 0:
            income, expense = Decimal("0"), abs(income)
        elif expense < 0 and income == 0:
            income, expense = abs(expense), Decimal("0")
        transaction_amount, debit_credit_flag = infer_debit_credit(income, expense)
        balance_value = updates.get("balance", current.get("balance"))
        balance = parse_amount(balance_value) if balance_value not in (None, "") else None

        normalized_updates = {
            "transaction_date": updates.get("transaction_date", current.get("transaction_date")),
            "transaction_time": updates.get("transaction_time", current.get("transaction_time")),
            "account_name": normalize_name(updates.get("account_name", current.get("account_name"))),
            "account_number": normalize_account_number(updates.get("account_number", current.get("account_number"))),
            "bank_name": normalize_name(updates.get("bank_name", current.get("bank_name"))),
            "income_amount": decimal_to_string(income),
            "expense_amount": decimal_to_string(expense),
            "transaction_amount": decimal_to_string(transaction_amount),
            "debit_credit_flag": debit_credit_flag,
            "balance": decimal_to_string(balance),
            "counterparty_name": normalize_name(updates.get("counterparty_name", current.get("counterparty_name"))),
            "counterparty_account": normalize_account_number(
                updates.get("counterparty_account", current.get("counterparty_account"))
            ),
            "counterparty_bank": normalize_name(updates.get("counterparty_bank", current.get("counterparty_bank"))),
            "transaction_summary": updates.get("transaction_summary", current.get("transaction_summary")),
        }

        with get_duckdb_connection() as conn:
            conn.execute(
                """
                UPDATE transactions
                SET transaction_date = ?, transaction_time = ?, account_name = ?, account_number = ?,
                    bank_name = ?, income_amount = ?, expense_amount = ?, transaction_amount = ?,
                    debit_credit_flag = ?, balance = ?, counterparty_name = ?, counterparty_account = ?,
                    counterparty_bank = ?, transaction_summary = ?, verification_status = 'reviewed',
                    manually_modified = TRUE, updated_at = CURRENT_TIMESTAMP
                WHERE project_id = ? AND transaction_id = ?
                """,
                [
                    normalized_updates["transaction_date"],
                    normalized_updates["transaction_time"],
                    normalized_updates["account_name"],
                    normalized_updates["account_number"],
                    normalized_updates["bank_name"],
                    normalized_updates["income_amount"],
                    normalized_updates["expense_amount"],
                    normalized_updates["transaction_amount"],
                    normalized_updates["debit_credit_flag"],
                    normalized_updates["balance"],
                    normalized_updates["counterparty_name"],
                    normalized_updates["counterparty_account"],
                    normalized_updates["counterparty_bank"],
                    normalized_updates["transaction_summary"],
                    project_id,
                    transaction_id,
                ],
            )
        from app.services.analysis_refresh_service import analysis_refresh_service
        from app.services.extended_field_service import extended_field_service
        from app.services.fund_source_service import fund_source_service

        fund_source_service.classify_transaction(project_id, transaction_id)
        extended_field_service.enrich_transaction(project_id, transaction_id)
        analysis_refresh_service.mark_changed(project_id, f"人工修正流水：{transaction_id}")
        return self.get_transaction(project_id, transaction_id)

    def create_review_tasks_for_file(
        self,
        *,
        project_id: str,
        source_file_id: str,
        transactions: list[StandardTransaction],
        row_errors: list[dict],
    ) -> int:
        issues = verify_balance_continuity(transactions)
        tx_by_id = {tx.transaction_id: tx for tx in transactions}
        balance_issue_ids = {issue["transaction_id"] for issue in issues}
        low_confidence = [
            {
                "transaction_id": tx.transaction_id,
                "issue_type": "LOW_CONFIDENCE",
                "issue_detail": "系统对该字段的识别把握不足，需要人工确认",
                "confidence": tx.extraction_confidence,
            }
            for tx in transactions
            if tx.extraction_confidence < (0.90 if tx.normalized_fields.get("extraction_method") == "ocr" else 0.95)
        ]
        direction_conflicts = [
            {
                "transaction_id": tx.transaction_id,
                "issue_type": "DIRECTION_CONFLICT",
                "issue_detail": "交易类型与借贷标志方向冲突，且余额连续性未能验证",
                "confidence": tx.extraction_confidence,
            }
            for tx in transactions
            if tx.transaction_id in balance_issue_ids and tx.normalized_fields.get("direction_conflict")
        ]
        review_transaction_ids = {
            *(issue["transaction_id"] for issue in issues),
            *(issue["transaction_id"] for issue in low_confidence),
            *(issue["transaction_id"] for issue in direction_conflicts),
        }
        if review_transaction_ids:
            with get_duckdb_connection() as duck:
                duck.executemany(
                    "UPDATE transactions SET verification_status = 'needs_review', updated_at = CURRENT_TIMESTAMP WHERE transaction_id = ?",
                    [[transaction_id] for transaction_id in review_transaction_ids],
                )

        task_count = 0
        with get_sqlite_connection() as conn:
            conn.execute("DELETE FROM review_tasks WHERE source_file_id = ?", (source_file_id,))
            # 同一版式错误通常会影响成百上千行，合并为文件级问题，避免制造海量重复复核任务。
            grouped_row_errors: dict[tuple[str, str], list[dict]] = {}
            for error in row_errors:
                key = (error["issue_type"], error["issue_detail"])
                grouped_row_errors.setdefault(key, []).append(error)
            for (issue_type, issue_detail), errors in grouped_row_errors.items():
                sample_rows = "、".join(str(item.get("source_row") or "") for item in errors[:8])
                conn.execute(
                    """
                    INSERT INTO review_tasks
                    (id, project_id, source_file_id, issue_type, issue_detail, confidence)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid4()),
                        project_id,
                        source_file_id,
                        issue_type,
                        f"{issue_detail}；共影响 {len(errors)} 行；示例原始行：{sample_rows}",
                        0.0,
                    ),
                )
                task_count += 1
            grouped_issues: dict[tuple[str, str], list[dict]] = {}
            for issue in issues:
                tx = tx_by_id.get(issue["transaction_id"])
                key = (issue["rule_code"], (tx.account_number if tx else "") or "")
                grouped_issues.setdefault(key, []).append(issue)
            for (_, account_number), issue_group in grouped_issues.items():
                issue = issue_group[0]
                sample_rows = "、".join(
                    str(tx_by_id[item["transaction_id"]].source_row or "")
                    for item in issue_group[:8]
                    if item["transaction_id"] in tx_by_id
                )
                conn.execute(
                    """
                    INSERT INTO review_tasks
                    (id, project_id, source_file_id, transaction_id, issue_type, issue_detail, confidence)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid4()),
                        project_id,
                        source_file_id,
                        issue["transaction_id"],
                        issue["rule_code"],
                        f"{issue['detail']}；账户：{account_number or '未提取'}；共影响 {len(issue_group)} 笔；示例原始行：{sample_rows}；系统计算值：{issue['expected_value']}；流水实际余额：{issue['actual_value']}",
                        0.0,
                    ),
                )
                task_count += 1
            grouped_confidence: dict[tuple[str, str], list[dict]] = {}
            for issue in low_confidence:
                tx = tx_by_id.get(issue["transaction_id"])
                key = ((tx.account_number if tx else "") or "", str((tx.normalized_fields if tx else {}).get("direction_source") or ""))
                grouped_confidence.setdefault(key, []).append(issue)
            for (account_number, direction_source), issue_group in grouped_confidence.items():
                issue = issue_group[0]
                conn.execute(
                    """
                    INSERT INTO review_tasks
                    (id, project_id, source_file_id, transaction_id, issue_type, issue_detail, confidence)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid4()),
                        project_id,
                        source_file_id,
                        issue["transaction_id"],
                        issue["issue_type"],
                        f"{issue['issue_detail']}；账户：{account_number or '未提取'}；原因：{direction_source or '字段识别不足'}；共影响 {len(issue_group)} 笔",
                        issue["confidence"],
                    ),
                )
                task_count += 1
            for issue in direction_conflicts:
                conn.execute(
                    """
                    INSERT INTO review_tasks
                    (id, project_id, source_file_id, transaction_id, issue_type, issue_detail, confidence)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid4()), project_id, source_file_id, issue["transaction_id"],
                        issue["issue_type"], issue["issue_detail"], issue["confidence"],
                    ),
                )
                task_count += 1
        return task_count

    def get_file_transaction_count(self, source_file_id: str) -> int:
        with get_duckdb_connection() as conn:
            return conn.execute(
                """SELECT
                     (SELECT COUNT(*) FROM transactions WHERE source_file_id = ?) +
                     (SELECT COUNT(*) FROM transaction_duplicate_evidence WHERE source_file_id = ?)""",
                [source_file_id, source_file_id],
            ).fetchone()[0]

    def get_file_duplicate_count(self, project_id: str, source_file_id: str) -> int:
        with get_duckdb_connection() as conn:
            return int(conn.execute(
                """SELECT COUNT(*) FROM transaction_duplicate_evidence
                   WHERE project_id = ? AND source_file_id = ?""",
                [project_id, source_file_id],
            ).fetchone()[0])

    def get_file_canonical_transaction_ids(self, project_id: str, source_file_id: str) -> set[str]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                "SELECT transaction_id FROM transactions WHERE project_id = ? AND source_file_id = ?",
                [project_id, source_file_id],
            ).fetchall()
        return {str(row[0]) for row in rows}

    def get_project_file_counts(self, project_id: str) -> dict[str, int]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """SELECT source_file_id, SUM(item_count) FROM (
                       SELECT source_file_id, COUNT(*) AS item_count
                       FROM transactions WHERE project_id = ? GROUP BY source_file_id
                       UNION ALL
                       SELECT source_file_id, COUNT(*) AS item_count
                       FROM transaction_duplicate_evidence WHERE project_id = ? GROUP BY source_file_id
                   ) grouped GROUP BY source_file_id""",
                [project_id, project_id],
            ).fetchall()
        return {str(source_file_id): int(count) for source_file_id, count in rows}


transaction_service = TransactionService()
