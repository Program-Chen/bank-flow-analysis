import sqlite3
from uuid import uuid4

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.services.log_service import write_operation_log
from app.services.account_identity_service import account_identity_service


class FlowRequestService:
    @staticmethod
    def _normalize_account(value: str) -> str:
        return account_identity_service.normalize_number(value)

    def list_items(self, project_id: str) -> list[dict]:
        # 兼容升级前已经导入的流水：打开清单时补做一次全项目同步。
        self.sync_imported_accounts(project_id)
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM flow_request_accounts WHERE project_id = ? ORDER BY CASE status WHEN 'pending' THEN 0 WHEN 'obtained' THEN 1 WHEN 'imported' THEN 2 ELSE 3 END, updated_at DESC",
                (project_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def add_item(self, project_id: str, payload: dict) -> dict:
        account_number = self._normalize_account(payload.get("account_number", ""))
        if not account_number:
            raise ValueError("缺少对方账号，无法加入待调取清单")
        imported_match = self.find_imported_account(project_id, account_number)
        if imported_match:
            matched_number = imported_match["matched_account_number"]
            if matched_number != account_number:
                raise ValueError(f"该账户已经在当前项目中，关联项目账号为 {matched_number}，无需加入待调取清单")
            raise ValueError("该账户已经在当前项目中，无需加入待调取清单")
        item_id = str(uuid4())
        with get_sqlite_connection() as conn:
            existing = conn.execute(
                "SELECT id FROM flow_request_accounts WHERE project_id = ? AND account_number = ?",
                (project_id, account_number),
            ).fetchone()
            if existing:
                item_id = existing["id"]
                conn.execute(
                    """UPDATE flow_request_accounts SET account_name = COALESCE(NULLIF(?, ''), account_name),
                       bank_name = COALESCE(NULLIF(?, ''), bank_name), trace_direction = ?, reason = ?,
                       source_transaction_id = COALESCE(NULLIF(?, ''), source_transaction_id),
                       status = CASE WHEN status = 'excluded' THEN 'pending' ELSE status END,
                       updated_at = CURRENT_TIMESTAMP WHERE id = ?""",
                    (payload.get("account_name", ""), payload.get("bank_name", ""), payload.get("trace_direction", "unknown"), payload.get("reason", ""), payload.get("source_transaction_id", ""), item_id),
                )
            else:
                conn.execute(
                    """INSERT INTO flow_request_accounts
                       (id, project_id, account_number, account_name, bank_name, trace_direction, reason, source_transaction_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (item_id, project_id, account_number, payload.get("account_name", ""), payload.get("bank_name", ""), payload.get("trace_direction", "unknown"), payload.get("reason", ""), payload.get("source_transaction_id", "")),
                )
        write_operation_log(project_id=project_id, user_id=None, action_type="add_flow_request_account", target_type="bank_account", target_id=account_number, detail=payload)
        return next(item for item in self.list_items(project_id) if item["id"] == item_id)

    def update_item(self, project_id: str, item_id: str, status: str, note: str = "") -> dict | None:
        if status not in {"pending", "obtained", "imported", "excluded"}:
            raise ValueError("清单状态无效")
        with get_sqlite_connection() as conn:
            changed = conn.execute(
                """UPDATE flow_request_accounts SET status = ?, note = ?,
                   imported_account_number = CASE WHEN ? = 'imported' THEN imported_account_number ELSE NULL END,
                   imported_card_number = CASE WHEN ? = 'imported' THEN imported_card_number ELSE NULL END,
                   imported_source_file_id = CASE WHEN ? = 'imported' THEN imported_source_file_id ELSE NULL END,
                   imported_source_filename = CASE WHEN ? = 'imported' THEN imported_source_filename ELSE NULL END,
                   imported_transaction_count = CASE WHEN ? = 'imported' THEN imported_transaction_count ELSE NULL END,
                   imported_at = CASE WHEN ? = 'imported' THEN imported_at ELSE NULL END,
                   updated_at = CURRENT_TIMESTAMP WHERE id = ? AND project_id = ?""",
                (status, note, status, status, status, status, status, status, item_id, project_id),
            ).rowcount
        if not changed:
            return None
        write_operation_log(project_id=project_id, user_id=None, action_type="update_flow_request_account", target_type="flow_request_account", target_id=item_id, detail={"status": status, "note": note})
        return next(item for item in self.list_items(project_id) if item["id"] == item_id)

    @staticmethod
    def _account_links(project_id: str) -> list[set[str]]:
        try:
            with get_sqlite_connection() as conn:
                aliases = conn.execute(
                    "SELECT canonical_number, alias_number FROM account_number_aliases WHERE project_id = ?",
                    (project_id,),
                ).fetchall()
                accounts = conn.execute(
                    "SELECT account_number, card_number FROM project_accounts WHERE project_id = ?",
                    (project_id,),
                ).fetchall()
        except sqlite3.OperationalError:
            return []
        return [
            {
                account_identity_service.normalize_number(value)
                for value in row if value
            }
            for row in [*aliases, *accounts]
        ]

    @staticmethod
    def _expand_related_account_numbers(target: str, links: list[set[str]]) -> set[str]:
        related = {target}
        # 关联账号可能经过多次归并，按关系逐层展开，直到没有新账号。
        changed = True
        while changed:
            changed = False
            for link in links:
                if related.intersection(link) and not link.issubset(related):
                    related.update(link)
                    changed = True
        return related

    def _related_account_numbers(self, project_id: str, account_number: str) -> set[str]:
        target = account_identity_service.normalize_number(account_number)
        if not target:
            return set()
        return self._expand_related_account_numbers(target, self._account_links(project_id))

    def find_imported_account(
        self,
        project_id: str,
        account_number: str,
        source_file_id: str | None = None,
    ) -> dict | None:
        requested_number = self._normalize_account(account_number)
        related = self._related_account_numbers(project_id, requested_number)
        if not related:
            return None
        placeholders = ", ".join("?" for _ in related)
        values = sorted(related)
        source_filter = " AND source_file_id = ?" if source_file_id else ""
        params = [project_id, *values, *values]
        if source_file_id:
            params.append(source_file_id)
        with get_duckdb_connection() as conn:
            row = conn.execute(
                f"""SELECT account_number, card_number, account_name, bank_name, source_file_id,
                           COUNT(*) AS transaction_count
                    FROM transactions
                    WHERE project_id = ?
                      AND (account_number IN ({placeholders}) OR card_number IN ({placeholders}))
                      {source_filter}
                    GROUP BY account_number, card_number, account_name, bank_name, source_file_id
                    ORDER BY COUNT(*) DESC
                    LIMIT 1""",
                params,
            ).fetchone()
        if not row:
            return None
        matched_account = self._normalize_account(row[0]) or self._normalize_account(row[1])
        matched_card = self._normalize_account(row[1])
        try:
            with get_sqlite_connection() as conn:
                source_file = conn.execute(
                    "SELECT original_filename FROM source_files WHERE id = ? AND project_id = ?",
                    (row[4], project_id),
                ).fetchone()
        except sqlite3.OperationalError:
            source_file = None
        return {
            "requested_account_number": requested_number,
            "matched_account_number": matched_account,
            "matched_card_number": matched_card,
            "account_name": row[2] or "",
            "bank_name": row[3] or "",
            "source_file_id": row[4],
            "source_filename": source_file["original_filename"] if source_file else "",
            "transaction_count": int(row[5] or 0),
            "matched_by_alias": requested_number not in {matched_account, matched_card},
        }

    def sync_imported_accounts(self, project_id: str, source_file_id: str | None = None) -> dict:
        """将成功入库的本方账户同步回待调取清单。"""
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """SELECT id, account_number, status, imported_source_file_id,
                          imported_account_number, imported_card_number,
                          imported_transaction_count
                   FROM flow_request_accounts
                   WHERE project_id = ? AND status IN ('pending', 'obtained')""",
                (project_id,),
            ).fetchall()
        if not rows:
            return {"updated_count": 0, "items": []}

        links = self._account_links(project_id)
        related_by_id = {
            row["id"]: self._expand_related_account_numbers(
                self._normalize_account(row["account_number"]), links
            )
            for row in rows
        }
        candidates = sorted({number for related in related_by_id.values() for number in related if number})
        if not candidates:
            return {"updated_count": 0, "items": []}
        placeholders = ", ".join("?" for _ in candidates)
        source_filter = " AND source_file_id = ?" if source_file_id else ""
        params = [project_id, *candidates, *candidates]
        if source_file_id:
            params.append(source_file_id)
        with get_duckdb_connection() as conn:
            imported_rows = conn.execute(
                f"""SELECT account_number, card_number, account_name, bank_name, source_file_id,
                           COUNT(*) AS transaction_count
                    FROM transactions
                    WHERE project_id = ?
                      AND (account_number IN ({placeholders}) OR card_number IN ({placeholders}))
                      {source_filter}
                    GROUP BY account_number, card_number, account_name, bank_name, source_file_id
                    ORDER BY COUNT(*) DESC""",
                params,
            ).fetchall()
        if not imported_rows:
            return {"updated_count": 0, "items": []}

        source_ids = sorted({item[4] for item in imported_rows if item[4]})
        source_names = {}
        if source_ids:
            source_placeholders = ", ".join("?" for _ in source_ids)
            with get_sqlite_connection() as conn:
                source_names = {
                    item["id"]: item["original_filename"]
                    for item in conn.execute(
                        f"SELECT id, original_filename FROM source_files WHERE project_id = ? AND id IN ({source_placeholders})",
                        (project_id, *source_ids),
                    ).fetchall()
                }

        matched_items = []
        for request_row in rows:
            related = related_by_id[request_row["id"]]
            imported_row = next(
                (
                    item for item in imported_rows
                    if related.intersection({self._normalize_account(item[0]), self._normalize_account(item[1])})
                ),
                None,
            )
            if not imported_row:
                continue
            requested_number = self._normalize_account(request_row["account_number"])
            matched_account = self._normalize_account(imported_row[0]) or self._normalize_account(imported_row[1])
            matched_card = self._normalize_account(imported_row[1])
            match = {
                "requested_account_number": requested_number,
                "matched_account_number": matched_account,
                "matched_card_number": matched_card,
                "account_name": imported_row[2] or "",
                "bank_name": imported_row[3] or "",
                "source_file_id": imported_row[4],
                "source_filename": source_names.get(imported_row[4], ""),
                "transaction_count": int(imported_row[5] or 0),
                "matched_by_alias": requested_number not in {matched_account, matched_card},
            }
            status_changed = request_row["status"] != "imported"
            should_update = (
                status_changed
                or request_row["imported_source_file_id"] != match["source_file_id"]
                or request_row["imported_account_number"] != match["matched_account_number"]
                or request_row["imported_card_number"] != match["matched_card_number"]
                or int(request_row["imported_transaction_count"] or 0) != match["transaction_count"]
            )
            if should_update:
                matched_items.append((request_row, match, status_changed))
        if not matched_items:
            return {"updated_count": 0, "items": []}

        updated_items = []
        with get_sqlite_connection() as conn:
            for row, match, status_changed in matched_items:
                conn.execute(
                    """UPDATE flow_request_accounts SET status = 'imported',
                       imported_account_number = ?, imported_card_number = ?,
                       imported_source_file_id = ?, imported_source_filename = ?,
                       imported_transaction_count = ?, imported_at = COALESCE(imported_at, CURRENT_TIMESTAMP),
                       updated_at = CURRENT_TIMESTAMP
                       WHERE id = ? AND project_id = ? AND status != 'excluded'""",
                    (
                        match["matched_account_number"], match["matched_card_number"],
                        match["source_file_id"], match["source_filename"],
                        match["transaction_count"], row["id"], project_id,
                    ),
                )
                if status_changed:
                    updated_items.append({"id": row["id"], **match})

        if updated_items:
            write_operation_log(
                project_id=project_id,
                user_id=None,
                action_type="sync_flow_request_imports",
                target_type="source_file" if source_file_id else "project",
                target_id=source_file_id or project_id,
                detail={"updated_count": len(updated_items), "items": updated_items},
            )
        return {"updated_count": len(updated_items), "items": updated_items}

    def reconcile_deleted_import(self, project_id: str, source_file_id: str) -> dict:
        """删除导入文件后，重新核对由该文件办结的待调取账户。"""
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """SELECT id, account_number FROM flow_request_accounts
                   WHERE project_id = ? AND status = 'imported' AND imported_source_file_id = ?""",
                (project_id, source_file_id),
            ).fetchall()
        if not rows:
            return {"rematched_count": 0, "reopened_count": 0, "items": []}

        rematched_count = 0
        reopened_count = 0
        changed_items = []
        with get_sqlite_connection() as conn:
            for row in rows:
                match = self.find_imported_account(project_id, row["account_number"])
                if match:
                    conn.execute(
                        """UPDATE flow_request_accounts SET status = 'imported',
                           imported_account_number = ?, imported_card_number = ?,
                           imported_source_file_id = ?, imported_source_filename = ?,
                           imported_transaction_count = ?, updated_at = CURRENT_TIMESTAMP
                           WHERE id = ? AND project_id = ?""",
                        (
                            match["matched_account_number"], match["matched_card_number"],
                            match["source_file_id"], match["source_filename"],
                            match["transaction_count"], row["id"], project_id,
                        ),
                    )
                    rematched_count += 1
                    changed_items.append({"id": row["id"], "result": "rematched"})
                    continue
                conn.execute(
                    """UPDATE flow_request_accounts SET status = 'obtained',
                       imported_account_number = NULL, imported_card_number = NULL,
                       imported_source_file_id = NULL, imported_source_filename = NULL,
                       imported_transaction_count = NULL, imported_at = NULL,
                       updated_at = CURRENT_TIMESTAMP
                       WHERE id = ? AND project_id = ?""",
                    (row["id"], project_id),
                )
                reopened_count += 1
                changed_items.append({"id": row["id"], "result": "reopened"})

        write_operation_log(
            project_id=project_id, user_id=None,
            action_type="reconcile_flow_requests_after_file_deletion",
            target_type="source_file", target_id=source_file_id,
            detail={
                "rematched_count": rematched_count,
                "reopened_count": reopened_count,
                "item_ids": [item["id"] for item in changed_items],
            },
        )
        return {
            "rematched_count": rematched_count,
            "reopened_count": reopened_count,
            "items": changed_items,
        }

    def _imported_accounts(self, project_id: str, numbers: list[str]) -> set[str]:
        numbers = [account_identity_service.normalize_number(number) for number in numbers if number]
        if not numbers:
            return set()
        links = self._account_links(project_id)
        related_by_number = {
            number: self._expand_related_account_numbers(number, links)
            for number in numbers
        }
        candidates = sorted({candidate for related in related_by_number.values() for candidate in related})
        placeholders = ", ".join("?" for _ in candidates)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT DISTINCT account_number, card_number FROM transactions
                    WHERE project_id = ?
                      AND (account_number IN ({placeholders}) OR card_number IN ({placeholders}))""",
                [project_id, *candidates, *candidates],
            ).fetchall()
        imported_aliases = {
            self._normalize_account(value)
            for row in rows for value in row if value
        }
        return {
            number for number, related in related_by_number.items()
            if related.intersection(imported_aliases)
        }


flow_request_service = FlowRequestService()
