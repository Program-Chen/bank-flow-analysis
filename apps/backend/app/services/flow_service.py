from app.db.duckdb import get_duckdb_connection
from app.services.analysis_scope_service import ANALYSIS_STATUSES
from app.services.transaction_service import transaction_service
from app.services.public_fund_service import public_fund_service
from app.services.account_identity_service import account_identity_service
from app.services.flow_request_service import flow_request_service


class FlowService:
    def list_account_transactions(self, project_id: str, account_number: str, direction: str, limit: int = 500, min_amount: float = 1000) -> list[dict]:
        # 来源追踪从一笔支出向前反查；去向追踪从一笔入账向后穿透。
        amount_field = "expense_amount" if direction == "source" else "income_amount"
        normalized_account = account_identity_service.normalize_number(account_number)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT transaction_id, source_file_id, source_page, source_row,
                           account_name, account_number, card_number, bank_name, transaction_date, transaction_time,
                           income_amount, expense_amount, balance, counterparty_name,
                           counterparty_account, counterparty_card_number, counterparty_bank, transaction_summary,
                           extraction_confidence, verification_status
                    FROM transactions WHERE project_id = ?
                      AND (
                            REPLACE(REPLACE(COALESCE(account_number, ''), ' ', ''), '-', '') = ?
                            OR REPLACE(REPLACE(COALESCE(card_number, ''), ' ', ''), '-', '') = ?
                          )
                      AND verification_status IN (?, ?) AND COALESCE({amount_field}, 0) > 0
                      AND COALESCE({amount_field}, 0) >= ?
                    ORDER BY transaction_date DESC, transaction_time DESC, source_row DESC LIMIT ?""",
                [
                    project_id, normalized_account, normalized_account, *ANALYSIS_STATUSES,
                    max(float(min_amount), 0), min(max(limit, 20), 2000),
                ],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        result = [dict(zip(columns, row)) for row in rows]
        for item in result:
            item["public_fund_tags"] = self._public_fund_tags(item)
        return result

    def list_income_transactions(self, project_id: str, limit: int = 100) -> list[dict]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT transaction_id, source_file_id, source_page, source_row,
                       account_name, account_number, bank_name, transaction_date,
                       income_amount, expense_amount, balance, counterparty_name,
                       counterparty_account, counterparty_card_number, counterparty_bank,
                       transaction_summary, extraction_confidence,
                       verification_status
                FROM transactions
                WHERE project_id = ?
                  AND verification_status IN (?, ?)
                  AND COALESCE(income_amount, 0) > 0
                ORDER BY income_amount DESC, transaction_date DESC
                LIMIT ?
                """,
                [project_id, *ANALYSIS_STATUSES, limit],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def trace_outflow(self, project_id: str, transaction_id: str, window_days: int = 3) -> dict | None:
        source = transaction_service.get_transaction(project_id, transaction_id)
        if not source:
            return None
        if float(source.get("income_amount") or 0) <= 0:
            raise ValueError("请选择一笔收入交易作为追踪起点")

        account_number = account_identity_service.normalize_number(
            source.get("account_number") or source.get("card_number")
        )
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT transaction_id, source_file_id, source_page, source_row,
                       account_name, account_number, bank_name, transaction_date,
                       income_amount, expense_amount, balance, counterparty_name,
                       counterparty_account, counterparty_card_number, counterparty_bank,
                       transaction_summary, extraction_confidence,
                       verification_status
                FROM transactions
                WHERE project_id = ?
                  AND verification_status IN (?, ?)
                  AND (
                        REPLACE(REPLACE(COALESCE(account_number, ''), ' ', ''), '-', '') = ?
                        OR REPLACE(REPLACE(COALESCE(card_number, ''), ' ', ''), '-', '') = ?
                      )
                  AND COALESCE(expense_amount, 0) > 0
                  AND transaction_date >= ?
                  AND transaction_date <= CAST(? AS DATE) + INTERVAL (? || ' days')
                  AND (
                        transaction_date > ?
                        OR (
                            transaction_date = ?
                            AND (
                                COALESCE(transaction_time, '') > COALESCE(?, '')
                                OR (
                                    COALESCE(transaction_time, '') = COALESCE(?, '')
                                    AND COALESCE(source_row, 0) > COALESCE(?, 0)
                                )
                            )
                        )
                      )
                  AND transaction_id != ?
                ORDER BY transaction_date ASC, source_row ASC
                """,
                [
                    project_id,
                    *ANALYSIS_STATUSES,
                    account_number,
                    account_number,
                    source.get("transaction_date"),
                    source.get("transaction_date"),
                    str(window_days),
                    source.get("transaction_date"),
                    source.get("transaction_date"),
                    source.get("transaction_time"),
                    source.get("transaction_time"),
                    source.get("source_row"),
                    transaction_id,
                ],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        source_amount = float(source.get("income_amount") or 0)
        min_path_amount = self._meaningful_path_amount(source_amount)
        outflows = [dict(zip(columns, row)) for row in rows]
        outflows = [item for item in outflows if float(item.get("expense_amount") or 0) >= min_path_amount]
        covered_amount = sum(float(item.get("expense_amount") or 0) for item in outflows)
        remaining = source_amount
        attributed_total = 0.0
        for item in outflows:
            if remaining < min_path_amount:
                break
            expense = float(item.get("expense_amount") or 0)
            attributed = min(max(remaining, 0), expense)
            if attributed <= 0:
                continue
            item["attributed_amount"] = f"{attributed:.2f}"
            item["attribution_ratio"] = round(attributed / expense, 4) if expense else 0
            item["attribution_method"] = "按转出时间先后估算"
            attributed_total += attributed
            remaining -= attributed
            item["public_fund_tags"] = self._public_fund_tags(item)
        attributed_outflows = [item for item in outflows if float(item.get("attributed_amount") or 0) > 0]
        self._mark_account_availability(project_id, attributed_outflows)
        _, direct_match, direct_conflict = self._resolve_account_reference(
            project_id, source.get("counterparty_account"), source.get("counterparty_card_number")
        )
        return {
            "source_transaction": source,
            "window_days": window_days,
            "outflows": attributed_outflows,
            "covered_amount": f"{covered_amount:.2f}",
            "source_amount": f"{source_amount:.2f}",
            "covered_ratio": round(attributed_total / source_amount, 4) if source_amount else 0,
            "attributed_amount": f"{attributed_total:.2f}",
            "unallocated_amount": f"{max(remaining, 0):.2f}",
            "minimum_path_amount": f"{min_path_amount:.2f}",
            "direct_counterparty_imported": bool(direct_match),
            "direct_counterparty_imported_match": direct_match,
            "direct_counterparty_account_conflict": direct_conflict,
            "attribution_notice": "系统按后续转出的时间顺序，估算这笔入账可能流向哪些交易。账户中有混合资金时，不能仅凭流水认定唯一去向。",
            "blind_spot_notice": "资金追踪结果仅覆盖当前项目中已经导入的账户和流水，未导入账户属于分析盲区。",
        }

    def trace_inflow(self, project_id: str, transaction_id: str, window_days: int = 7) -> dict | None:
        target = transaction_service.get_transaction(project_id, transaction_id)
        if not target:
            return None
        if float(target.get("expense_amount") or 0) <= 0:
            raise ValueError("请选择一笔支出交易作为来源追踪终点")
        account_number = account_identity_service.normalize_number(
            target.get("account_number") or target.get("card_number")
        )
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """SELECT transaction_id, source_file_id, source_page, source_row,
                          account_name, account_number, bank_name, transaction_date, transaction_time,
                          income_amount, expense_amount, balance, counterparty_name,
                          counterparty_account, counterparty_card_number, counterparty_bank,
                          transaction_summary,
                          extraction_confidence, verification_status
                   FROM transactions WHERE project_id = ? AND verification_status IN (?, ?)
                     AND (
                           REPLACE(REPLACE(COALESCE(account_number, ''), ' ', ''), '-', '') = ?
                           OR REPLACE(REPLACE(COALESCE(card_number, ''), ' ', ''), '-', '') = ?
                         )
                     AND COALESCE(income_amount, 0) > 0
                     AND transaction_date <= ?
                     AND transaction_date >= CAST(? AS DATE) - INTERVAL (? || ' days')
                     AND (
                           transaction_date < ?
                           OR (
                               transaction_date = ?
                               AND (
                                   COALESCE(transaction_time, '') < COALESCE(?, '23:59:59')
                                   OR (
                                       COALESCE(transaction_time, '') = COALESCE(?, '23:59:59')
                                       AND COALESCE(source_row, 0) < COALESCE(?, 2147483647)
                                   )
                               )
                           )
                         )
                     AND transaction_id != ?
                   ORDER BY transaction_date DESC, transaction_time DESC, source_row DESC""",
                [
                    project_id, *ANALYSIS_STATUSES, account_number, account_number,
                    target.get("transaction_date"), target.get("transaction_date"), str(window_days),
                    target.get("transaction_date"), target.get("transaction_date"),
                    target.get("transaction_time"), target.get("transaction_time"), target.get("source_row"),
                    transaction_id,
                ],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        target_amount = float(target.get("expense_amount") or 0)
        min_path_amount = self._meaningful_path_amount(target_amount)
        inflows = [dict(zip(columns, row)) for row in rows]
        inflows = [item for item in inflows if float(item.get("income_amount") or 0) >= min_path_amount]
        remaining, attributed_total = target_amount, 0.0
        for item in inflows:
            if remaining < min_path_amount:
                break
            income = float(item.get("income_amount") or 0)
            attributed = min(max(remaining, 0), income)
            item["attributed_amount"] = f"{attributed:.2f}"
            item["attribution_ratio"] = round(attributed / income, 4) if income else 0
            item["attribution_method"] = "按最近入账时间估算"
            item["public_fund_tags"] = self._public_fund_tags(item)
            attributed_total += attributed
            remaining -= attributed
            if remaining < min_path_amount:
                break
        used = [item for item in inflows if float(item.get("attributed_amount") or 0) > 0]
        self._mark_account_availability(project_id, used)
        _, direct_match, direct_conflict = self._resolve_account_reference(
            project_id, target.get("counterparty_account"), target.get("counterparty_card_number")
        )
        return {
            "target_transaction": target,
            "window_days": window_days,
            "inflows": used,
            "target_amount": f"{target_amount:.2f}",
            "attributed_amount": f"{attributed_total:.2f}",
            "unallocated_amount": f"{max(remaining, 0):.2f}",
            "minimum_path_amount": f"{min_path_amount:.2f}",
            "covered_ratio": round(attributed_total / target_amount, 4) if target_amount else 0,
            "public_fund_tags": sorted({tag for item in used for tag in item.get("public_fund_tags", [])}),
            "direct_counterparty_imported": bool(direct_match),
            "direct_counterparty_imported_match": direct_match,
            "direct_counterparty_account_conflict": direct_conflict,
            "attribution_notice": "系统从这笔支出向前查找最近的入账，估算可能的资金来源。账户中有混合资金时，不能仅凭流水认定唯一来源。",
            "blind_spot_notice": "资金来源追踪仅覆盖当前项目已导入流水，窗口外或未导入账户属于分析盲区。",
        }

    def _public_fund_tags(self, item: dict) -> list[str]:
        return public_fund_service.classify(item)

    def trace_multi_level(self, project_id: str, transaction_id: str, window_days: int = 3, max_depth: int = 3, direction: str = "destination") -> dict | None:
        if direction == "source":
            return self.trace_multi_source(project_id, transaction_id, window_days, max_depth)
        if direction != "destination":
            raise ValueError("追踪方向无效")
        source = transaction_service.get_transaction(project_id, transaction_id)
        if not source:
            return None
        source_income_amount = float(source.get("income_amount") or 0)
        source_expense_amount = float(source.get("expense_amount") or 0)
        if source_income_amount <= 0 and source_expense_amount <= 0:
            raise ValueError("该笔交易没有可追踪金额")

        max_depth = min(max(int(max_depth), 1), 5)
        paths: list[dict] = []
        cycles: list[dict] = []
        if source_income_amount > 0:
            start_account = source.get("account_number") or ""
            start_level = 0
            account_chain = [start_account or "未识别账户"]
            available_amount = source_income_amount
        else:
            start_account, _, _ = self._resolve_account_reference(
                project_id, source.get("counterparty_account"), source.get("counterparty_card_number")
            )
            start_level = 1
            account_chain = [source.get("account_number") or "未识别账户", start_account or source.get("counterparty_name") or "未识别去向"]
            available_amount = source_expense_amount
        queue = [(start_account, source, available_amount, start_level, [transaction_id], account_chain)]
        visited: set[tuple[str, str]] = set()
        while queue:
            account_number, parent, available_amount, level, path_ids, account_chain = queue.pop(0)
            if level >= max_depth or not account_number:
                continue
            outflows = self._find_outflows(
                project_id, account_number, parent.get("transaction_date"),
                parent.get("transaction_time"), parent.get("source_row"), window_days, path_ids,
            )
            remaining = max(available_amount, 0)
            min_path_amount = self._meaningful_path_amount(available_amount)
            for outflow in outflows:
                if remaining < min_path_amount:
                    break
                outflow_amount = float(outflow.get("expense_amount") or 0)
                if outflow_amount < min_path_amount:
                    continue
                possible_amount = min(remaining, outflow_amount)
                if possible_amount <= 0:
                    continue
                next_ids = [*path_ids, outflow["transaction_id"]]
                path_key = (account_number, outflow["transaction_id"])
                if path_key in visited:
                    continue
                visited.add(path_key)
                amount = possible_amount
                remaining -= possible_amount
                raw_next_account = outflow.get("counterparty_account") or ""
                raw_next_card = outflow.get("counterparty_card_number") or ""
                next_account, imported_match, field_conflict = self._resolve_account_reference(
                    project_id, raw_next_account, raw_next_card
                )
                next_chain = [
                    *account_chain,
                    next_account or raw_next_account or raw_next_card
                    or outflow.get("counterparty_name") or "未识别去向",
                ]
                if next_account and next_account in account_chain:
                    cycles.append({"account_chain": next_chain, "transaction_ids": next_ids, "amount": f"{amount:.2f}", "message": "资金路径回到已出现账户，需人工核查是否存在循环或回流"})
                imported = bool(imported_match)
                outflow["counterparty_imported"] = imported
                outflow["counterparty_imported_match"] = imported_match
                outflow["account_field_conflict"] = field_conflict
                paths.append({
                    "level": level + 1,
                    "transaction_ids": next_ids,
                    "account_chain": next_chain,
                    "outflow": outflow,
                    "amount": f"{amount:.2f}",
                    "full_transaction_amount": f"{outflow_amount:.2f}",
                    "next_account_tracked": imported,
                    "account_field_conflict": field_conflict,
                    "stop_reason": "" if imported else (
                        "对方账号与银行卡号分别指向不同的已导入账户，请先核对原始流水"
                        if field_conflict else
                        ("对方账户流水未导入当前项目" if next_account else "流水中缺少对方账号")
                    ),
                })
                if imported:
                    queue.append((next_account, outflow, amount, level + 1, next_ids, next_chain))

        covered_amount = sum(float(item["amount"]) for item in paths if item["level"] == 1)
        source_amount = source_income_amount or source_expense_amount
        if source_expense_amount > 0:
            covered_amount = source_expense_amount if start_account else 0
        return {
            "source_transaction": source,
            "window_days": window_days,
            "max_depth": max_depth,
            "paths": paths,
            "first_level_amount": f"{covered_amount:.2f}",
            "source_amount": f"{source_amount:.2f}",
            "first_level_ratio": round(covered_amount / source_amount, 4) if source_amount else 0,
            "cycles": cycles,
            "direction": "destination",
            "untracked_accounts": self._untracked_accounts(paths),
            "blind_spot_notice": "多层追踪仅覆盖当前项目中已导入且对方账号可匹配的账户和流水，未导入账户或未识别对方账号属于分析盲区。",
        }

    def trace_multi_source(self, project_id: str, transaction_id: str, window_days: int = 3, max_depth: int = 3) -> dict | None:
        target = transaction_service.get_transaction(project_id, transaction_id)
        if not target:
            return None
        target_income_amount = float(target.get("income_amount") or 0)
        target_expense_amount = float(target.get("expense_amount") or 0)
        if target_income_amount <= 0 and target_expense_amount <= 0:
            raise ValueError("该笔交易没有可追踪金额")
        max_depth = min(max(int(max_depth), 1), 5)
        if target_expense_amount > 0:
            start_account = target.get("account_number") or ""
            start_level = 0
            account_chain = [start_account or "未识别账户"]
            needed_amount = target_expense_amount
        else:
            start_account, _, _ = self._resolve_account_reference(
                project_id, target.get("counterparty_account"), target.get("counterparty_card_number")
            )
            start_level = 1
            account_chain = [target.get("account_number") or "未识别账户", start_account or target.get("counterparty_name") or "未识别来源"]
            needed_amount = target_income_amount
        queue = [(start_account, target, needed_amount, start_level, [transaction_id], account_chain)]
        paths: list[dict] = []
        cycles: list[dict] = []
        visited: set[tuple[str, str]] = set()
        while queue:
            account_number, child, needed_amount, level, path_ids, account_chain = queue.pop(0)
            if level >= max_depth or not account_number:
                continue
            inflows = self._find_inflows(
                project_id, account_number, child.get("transaction_date"),
                child.get("transaction_time"), child.get("source_row"), window_days, path_ids,
            )
            remaining = max(needed_amount, 0)
            min_path_amount = self._meaningful_path_amount(needed_amount)
            for inflow in inflows:
                if remaining < min_path_amount:
                    break
                inflow_amount = float(inflow.get("income_amount") or 0)
                if inflow_amount < min_path_amount:
                    continue
                possible_amount = min(remaining, inflow_amount)
                if possible_amount <= 0:
                    continue
                path_key = (account_number, inflow["transaction_id"])
                if path_key in visited:
                    continue
                visited.add(path_key)
                raw_upstream_account = inflow.get("counterparty_account") or ""
                raw_upstream_card = inflow.get("counterparty_card_number") or ""
                upstream_account, imported_match, field_conflict = self._resolve_account_reference(
                    project_id, raw_upstream_account, raw_upstream_card
                )
                next_ids = [*path_ids, inflow["transaction_id"]]
                next_chain = [
                    *account_chain,
                    upstream_account or raw_upstream_account or raw_upstream_card
                    or inflow.get("counterparty_name") or "未识别来源",
                ]
                imported = bool(imported_match)
                inflow["counterparty_imported"] = imported
                inflow["counterparty_imported_match"] = imported_match
                inflow["account_field_conflict"] = field_conflict
                remaining -= possible_amount
                if upstream_account and upstream_account in account_chain:
                    cycles.append({"account_chain": next_chain, "transaction_ids": next_ids, "amount": f"{possible_amount:.2f}", "message": "资金来源路径回到已出现账户，需人工核查是否存在循环或回流"})
                paths.append({
                    "level": level + 1,
                    "transaction_ids": next_ids,
                    "account_chain": next_chain,
                    "inflow": inflow,
                    "amount": f"{possible_amount:.2f}",
                    "full_transaction_amount": f"{inflow_amount:.2f}",
                    "next_account_tracked": imported,
                    "account_field_conflict": field_conflict,
                    "stop_reason": "" if imported else (
                        "对方账号与银行卡号分别指向不同的已导入账户，请先核对原始流水"
                        if field_conflict else
                        ("付款方账户流水未导入当前项目" if upstream_account else "流水中缺少付款方账号")
                    ),
                })
                if imported:
                    queue.append((upstream_account, inflow, possible_amount, level + 1, next_ids, next_chain))
        first_level_amount = sum(float(item["amount"]) for item in paths if item["level"] == 1)
        target_amount = target_expense_amount or target_income_amount
        if target_income_amount > 0:
            first_level_amount = target_income_amount if start_account else 0
        return {
            "target_transaction": target,
            "window_days": window_days,
            "max_depth": max_depth,
            "paths": paths,
            "first_level_amount": f"{first_level_amount:.2f}",
            "target_amount": f"{target_amount:.2f}",
            "first_level_ratio": round(first_level_amount / target_amount, 4) if target_amount else 0,
            "cycles": cycles,
            "direction": "source",
            "untracked_accounts": self._untracked_accounts(paths),
            "blind_spot_notice": "多层来源追踪仅覆盖当前项目已导入的账户。付款方账户未导入或缺少账号时，路径会停在该层。",
        }

    def _find_outflows(self, project_id: str, account_number: str, start_date, start_time, start_row, window_days: int, excluded_ids: list[str]) -> list[dict]:
        if not start_date:
            return []
        placeholders = ", ".join("?" for _ in excluded_ids) or "NULL"
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT transaction_id, source_file_id, source_page, source_row,
                       account_name, account_number, bank_name, transaction_date,
                       income_amount, expense_amount, balance, counterparty_name,
                       counterparty_account, counterparty_card_number, counterparty_bank,
                       transaction_summary, extraction_confidence,
                       verification_status
                FROM transactions
                WHERE project_id = ? AND verification_status IN (?, ?)
                  AND (
                        REPLACE(REPLACE(COALESCE(account_number, ''), ' ', ''), '-', '') = ?
                        OR REPLACE(REPLACE(COALESCE(card_number, ''), ' ', ''), '-', '') = ?
                      )
                  AND COALESCE(expense_amount, 0) > 0
                  AND transaction_date >= ?
                  AND transaction_date <= CAST(? AS DATE) + INTERVAL (? || ' days')
                  AND (
                        transaction_date > ?
                        OR (
                            transaction_date = ?
                            AND (
                                COALESCE(transaction_time, '') > COALESCE(?, '')
                                OR (COALESCE(transaction_time, '') = COALESCE(?, '') AND COALESCE(source_row, 0) > COALESCE(?, 0))
                            )
                        )
                      )
                  AND transaction_id NOT IN ({placeholders})
                ORDER BY transaction_date ASC, source_row ASC
                """,
                [
                    project_id, *ANALYSIS_STATUSES, account_number, account_number,
                    start_date, start_date, str(window_days), start_date, start_date,
                    start_time, start_time, start_row, *excluded_ids,
                ],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def _find_inflows(self, project_id: str, account_number: str, end_date, end_time, end_row, window_days: int, excluded_ids: list[str]) -> list[dict]:
        if not end_date:
            return []
        placeholders = ", ".join("?" for _ in excluded_ids) or "NULL"
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT transaction_id, source_file_id, source_page, source_row,
                           account_name, account_number, bank_name, transaction_date, transaction_time,
                           income_amount, expense_amount, balance, counterparty_name,
                           counterparty_account, counterparty_card_number, counterparty_bank,
                           transaction_summary,
                           extraction_confidence, verification_status
                    FROM transactions WHERE project_id = ? AND verification_status IN (?, ?)
                      AND (
                            REPLACE(REPLACE(COALESCE(account_number, ''), ' ', ''), '-', '') = ?
                            OR REPLACE(REPLACE(COALESCE(card_number, ''), ' ', ''), '-', '') = ?
                          )
                      AND COALESCE(income_amount, 0) > 0
                      AND transaction_date <= ?
                      AND transaction_date >= CAST(? AS DATE) - INTERVAL (? || ' days')
                      AND (
                            transaction_date < ?
                            OR (
                                transaction_date = ?
                                AND (
                                    COALESCE(transaction_time, '') < COALESCE(?, '23:59:59')
                                    OR (COALESCE(transaction_time, '') = COALESCE(?, '23:59:59') AND COALESCE(source_row, 0) < COALESCE(?, 2147483647))
                                )
                            )
                          )
                      AND transaction_id NOT IN ({placeholders})
                    ORDER BY transaction_date DESC, transaction_time DESC, source_row DESC""",
                [
                    project_id, *ANALYSIS_STATUSES, account_number, account_number,
                    end_date, end_date, str(window_days), end_date, end_date,
                    end_time, end_time, end_row, *excluded_ids,
                ],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def _account_is_imported(self, project_id: str, account_number, card_number=None) -> bool:
        return bool(self._account_import_match(project_id, account_number, card_number))

    @staticmethod
    def _resolve_account_reference(
        project_id: str, account_number, card_number=None,
    ) -> tuple[str, dict | None, bool]:
        candidates = {
            normalized
            for value in (account_number, card_number)
            if (normalized := account_identity_service.normalize_number(value))
        }
        matches: dict[str, dict] = {}
        for candidate in candidates:
            match = flow_request_service.find_imported_account(project_id, candidate)
            if match:
                matches[match["matched_account_number"]] = match
        if len(matches) > 1:
            return "", None, True
        if not matches:
            fallback = account_identity_service.normalize_number(account_number or card_number)
            return fallback, None, False
        result = next(iter(matches.values()))
        match = {**result, "matched_input_numbers": sorted(candidates)}
        return match["matched_account_number"], match, False

    @classmethod
    def _account_import_match(cls, project_id: str, account_number, card_number=None) -> dict | None:
        return cls._resolve_account_reference(project_id, account_number, card_number)[1]

    def _resolve_imported_account(self, project_id: str, account_number, card_number=None) -> str:
        return self._resolve_account_reference(project_id, account_number, card_number)[0]

    def _mark_account_availability(self, project_id: str, items: list[dict]) -> None:
        for item in items:
            _, match, field_conflict = self._resolve_account_reference(
                project_id, item.get("counterparty_account"), item.get("counterparty_card_number")
            )
            item["counterparty_imported"] = bool(match)
            item["counterparty_imported_match"] = match
            item["account_field_conflict"] = field_conflict

    @staticmethod
    def _untracked_accounts(paths: list[dict]) -> list[dict]:
        found: dict[str, dict] = {}
        for path in paths:
            if path.get("next_account_tracked"):
                continue
            transaction = path.get("outflow") or path.get("inflow") or {}
            account_number = str(
                transaction.get("counterparty_account")
                or transaction.get("counterparty_card_number") or ""
            )
            if not account_number:
                continue
            found.setdefault(account_number, {
                "account_number": account_number,
                "card_number": str(transaction.get("counterparty_card_number") or ""),
                "account_name": transaction.get("counterparty_name") or "",
                "bank_name": transaction.get("counterparty_bank") or "",
                "level": path.get("level"),
                "source_transaction_id": transaction.get("transaction_id") or "",
                "reason": path.get("stop_reason") or "该账户流水未导入当前项目",
                "requestable": not bool(path.get("account_field_conflict")),
            })
        return list(found.values())

    @staticmethod
    def _meaningful_path_amount(base_amount: float) -> float:
        """过滤零碎日常交易，保留对当前资金有实际解释价值的路径。"""
        return min(1000.0, max(100.0, float(base_amount or 0) * 0.01))


flow_service = FlowService()
