from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.services.analysis_scope_service import ANALYSIS_STATUSES


class SearchService:
    def search(
        self,
        *,
        keyword: str | None = None,
        project_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        min_amount: float | None = None,
        max_amount: float | None = None,
        limit: int = 200,
    ) -> dict:
        keyword = (keyword or "").strip() or None
        if min_amount is not None and min_amount < 0:
            raise ValueError("最低金额不能小于0")
        if max_amount is not None and max_amount < 0:
            raise ValueError("最高金额不能小于0")
        if min_amount is not None and max_amount is not None and min_amount > max_amount:
            raise ValueError("最低金额不能大于最高金额")
        project_map = self._projects(project_id)
        project_ids = list(project_map)
        if not project_ids:
            return {"total": 0, "items": []}

        conditions = ["verification_status IN (?, ?)"]
        params: list = [*ANALYSIS_STATUSES]
        if project_ids:
            conditions.append(f"project_id IN ({', '.join('?' for _ in project_ids)})")
            params.extend(project_ids)
        if keyword:
            conditions.append(
                "(" + " OR ".join(
                    f"LOWER(COALESCE({field}, '')) LIKE LOWER(?)"
                    for field in (
                        "account_name", "account_number", "card_number", "counterparty_name",
                        "counterparty_account", "counterparty_card_number", "transaction_summary",
                        "original_raw_text", "bank_name", "bank_serial_number",
                    )
                ) + ")"
            )
            params.extend([f"%{keyword}%"] * 10)
        if start_date:
            conditions.append("transaction_date >= ?")
            params.append(start_date)
        if end_date:
            conditions.append("transaction_date <= ?")
            params.append(end_date)
        if min_amount is not None:
            conditions.append("GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) >= ?")
            params.append(min_amount)
        if max_amount is not None:
            conditions.append("GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) <= ?")
            params.append(max_amount)

        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT transaction_id, project_id, source_file_id, source_page, source_row,
                       account_name, account_number, card_number, bank_name, transaction_date, transaction_time,
                       income_amount, expense_amount, balance, counterparty_name,
                       COALESCE(NULLIF(counterparty_account, ''), counterparty_card_number) AS counterparty_account,
                       counterparty_card_number, counterparty_bank,
                       transaction_summary, extraction_confidence, verification_status
                FROM transactions
                WHERE {' AND '.join(conditions)}
                ORDER BY transaction_date DESC NULLS LAST, source_row DESC NULLS LAST
                LIMIT ?
                """,
                [*params, max(1, min(limit, 500))],
            ).fetchall()
            columns = [item[0] for item in conn.description]

        items = [dict(zip(columns, row)) for row in rows]
        filenames = self._source_filenames({item["source_file_id"] for item in items})
        for item in items:
            item["project_name"] = project_map.get(item["project_id"], {}).get("project_name", "")
            item["project_code"] = project_map.get(item["project_id"], {}).get("project_code", "")
            item["source_filename"] = filenames.get(item["source_file_id"], "")

        project_items = [
            {"result_type": "project", **project}
            for project in project_map.values()
            if keyword and self._project_matches(project, keyword)
        ]
        entity_items = self._entity_items(project_ids, keyword) if keyword else []
        transaction_items = [{"result_type": "transaction", **item} for item in items]
        all_items = project_items + entity_items + transaction_items
        counts: dict[str, int] = {}
        for item in all_items:
            counts[item["result_type"]] = counts.get(item["result_type"], 0) + 1
        return {"total": len(all_items), "items": all_items, "counts": counts}

    def _entity_items(self, project_ids: list[str], keyword: str) -> list[dict]:
        if not project_ids:
            return []
        placeholders = ", ".join("?" for _ in project_ids)
        like = f"%{keyword}%"
        results: list[dict] = []
        with get_sqlite_connection() as conn:
            project_rows = conn.execute(
                f"SELECT id, project_name, project_code FROM projects WHERE id IN ({placeholders})", project_ids
            ).fetchall()
            project_map = {row["id"]: dict(row) for row in project_rows}
            people = conn.execute(
                f"""SELECT id, project_id, person_name, aliases, id_card_no, phone, role_tag, verification_status
                    FROM project_people WHERE project_id IN ({placeholders})
                      AND (person_name LIKE ? OR COALESCE(aliases,'') LIKE ? OR COALESCE(id_card_no,'') LIKE ? OR COALESCE(phone,'') LIKE ? OR COALESCE(role_tag,'') LIKE ?)
                    LIMIT 100""", [*project_ids, *([like] * 5)]
            ).fetchall()
            companies = conn.execute(
                f"""SELECT id, project_id, company_name, short_name, credit_code, verification_status
                    FROM project_companies WHERE project_id IN ({placeholders})
                      AND (company_name LIKE ? OR COALESCE(short_name,'') LIKE ? OR COALESCE(credit_code,'') LIKE ?)
                    LIMIT 100""", [*project_ids, *([like] * 3)]
            ).fetchall()
            accounts = conn.execute(
                f"""SELECT id, project_id, account_name, account_number, card_number, bank_name, account_type, verification_status
                    FROM project_accounts WHERE project_id IN ({placeholders})
                      AND (COALESCE(account_name,'') LIKE ? OR account_number LIKE ? OR COALESCE(card_number,'') LIKE ? OR COALESCE(bank_name,'') LIKE ?)
                    LIMIT 100""", [*project_ids, *([like] * 4)]
            ).fetchall()
            files = conn.execute(
                f"""SELECT id, project_id, original_filename, file_type, import_status, created_at
                    FROM source_files WHERE project_id IN ({placeholders}) AND import_status != 'deleted'
                      AND original_filename LIKE ? LIMIT 100""", [*project_ids, like]
            ).fetchall()
        for result_type, rows in (("person", people), ("company", companies), ("account", accounts), ("source_file", files)):
            for row in rows:
                item = dict(row)
                project = project_map[item["project_id"]]
                item["project_name"] = project["project_name"]
                item["project_code"] = project["project_code"]
                item["result_type"] = result_type
                results.append(item)
        return results

    def _projects(self, project_id: str | None) -> dict[str, dict]:
        conditions = ["status != 'deleted'"]
        params: list = []
        if project_id:
            conditions.append("id = ?")
            params.append(project_id)
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                f"SELECT id, project_name, project_code, description, status FROM projects WHERE {' AND '.join(conditions)} ORDER BY updated_at DESC",
                params,
            ).fetchall()
        return {row["id"]: dict(row) for row in rows}

    def _project_matches(self, project: dict, keyword: str) -> bool:
        value = " ".join(str(project.get(key) or "") for key in ("project_name", "project_code", "description"))
        return keyword.lower() in value.lower()

    def _source_filenames(self, file_ids: set[str]) -> dict[str, str]:
        if not file_ids:
            return {}
        placeholders = ", ".join("?" for _ in file_ids)
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                f"SELECT id, original_filename FROM source_files WHERE id IN ({placeholders})",
                list(file_ids),
            ).fetchall()
        return {row["id"]: row["original_filename"] for row in rows}


search_service = SearchService()
