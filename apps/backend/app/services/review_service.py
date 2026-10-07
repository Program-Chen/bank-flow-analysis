import re
from decimal import Decimal, InvalidOperation

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection, rows_to_dicts
from app.services.log_service import write_operation_log
from app.services.transaction_service import transaction_service


class ReviewService:
    def list_review_tasks(self, project_id: str, status: str | None = None, page: int = 1, page_size: int = 50) -> dict:
        page = max(page, 1)
        page_size = min(max(page_size, 10), 200)
        query = """
            SELECT rt.*, sf.original_filename
            FROM review_tasks rt
            LEFT JOIN source_files sf ON sf.id = rt.source_file_id
            WHERE rt.project_id = ?
        """
        params: list[str] = [project_id]
        if status:
            query += " AND rt.status = ?"
            params.append(status)
        query += " ORDER BY rt.created_at DESC LIMIT ? OFFSET ?"
        query_params = [*params, page_size, (page - 1) * page_size]

        with get_sqlite_connection() as conn:
            rows = rows_to_dicts(conn.execute(query, tuple(query_params)).fetchall())
            count_query = "SELECT COUNT(*) FROM review_tasks WHERE project_id = ?"
            count_params: list[str] = [project_id]
            if status:
                count_query += " AND status = ?"
                count_params.append(status)
            total = conn.execute(count_query, tuple(count_params)).fetchone()[0]

        transactions = self._get_transactions_for_tasks([row["transaction_id"] for row in rows if row.get("transaction_id")])
        for row in rows:
            row["transaction"] = transactions.get(row.get("transaction_id"))
            row.update(describe_review_issue(row))
        return {"items": rows, "total": total, "page": page, "page_size": page_size}

    def update_task_status(
        self,
        *,
        project_id: str,
        task_id: str,
        status: str,
        conclusion: str | None = None,
        mark_analysis_changed: bool = True,
    ) -> dict | None:
        if status not in {"pending", "confirmed", "false_positive"}:
            raise ValueError("复核状态无效")

        with get_sqlite_connection() as conn:
            current = conn.execute(
                """
                SELECT * FROM review_tasks
                WHERE id = ? AND project_id = ?
                """,
                (task_id, project_id),
            ).fetchone()
            if not current:
                return None

            conn.execute(
                """
                UPDATE review_tasks
                SET status = ?, reviewed_at = CURRENT_TIMESTAMP, reviewed_by = ?, issue_detail = COALESCE(?, issue_detail)
                WHERE id = ? AND project_id = ?
                """,
                (status, "本地用户", conclusion, task_id, project_id),
            )
            updated = dict(
                conn.execute(
                    "SELECT * FROM review_tasks WHERE id = ? AND project_id = ?",
                    (task_id, project_id),
                ).fetchone()
            )

        if updated.get("transaction_id") and status == "confirmed":
            self._mark_transaction_reviewed(updated["transaction_id"])
            if mark_analysis_changed:
                from app.services.analysis_refresh_service import analysis_refresh_service
                analysis_refresh_service.mark_changed(project_id, f"确认流水复核：{updated['transaction_id']}")

        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="review_task",
            target_type="review_task",
            target_id=task_id,
            detail={"status": status, "transaction_id": updated.get("transaction_id")},
        )
        return updated

    def correct_transaction_for_task(
        self,
        *,
        project_id: str,
        task_id: str,
        transaction_payload: dict,
    ) -> dict | None:
        with get_sqlite_connection() as conn:
            task = conn.execute(
                """
                SELECT * FROM review_tasks
                WHERE id = ? AND project_id = ?
                """,
                (task_id, project_id),
            ).fetchone()
        if not task:
            return None
        task_dict = dict(task)
        transaction_id = task_dict.get("transaction_id")
        if not transaction_id:
            raise ValueError("该复核任务没有关联交易，暂不支持字段修正")

        transaction = transaction_service.update_transaction_fields(project_id, transaction_id, transaction_payload)
        if not transaction:
            raise ValueError("关联交易不存在")
        self.update_task_status(
            project_id=project_id,
            task_id=task_id,
            status="confirmed",
            conclusion="人工修正后通过",
            mark_analysis_changed=False,
        )
        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="correct_transaction",
            target_type="transaction",
            target_id=transaction_id,
            detail={"review_task_id": task_id, "fields": sorted(transaction_payload.keys())},
        )
        return transaction

    def _get_transactions_for_tasks(self, transaction_ids: list[str]) -> dict[str, dict]:
        if not transaction_ids:
            return {}
        placeholders = ", ".join(["?"] * len(transaction_ids))
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT transaction_id, source_file_id, source_page, source_row,
                       account_name, account_number, bank_name, transaction_date,
                       income_amount, expense_amount, balance, counterparty_name,
                       counterparty_account, counterparty_bank, transaction_summary, original_raw_text,
                       extraction_confidence, verification_status
                FROM transactions
                WHERE transaction_id IN ({placeholders})
                """,
                transaction_ids,
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return {row[0]: dict(zip(columns, row)) for row in rows}

    def _mark_transaction_reviewed(self, transaction_id: str) -> None:
        with get_duckdb_connection() as conn:
            conn.execute(
                """
                UPDATE transactions
                SET verification_status = 'reviewed', updated_at = CURRENT_TIMESTAMP
                WHERE transaction_id = ?
                """,
                [transaction_id],
            )


review_service = ReviewService()


def _detail_value(detail: str, label: str) -> str | None:
    match = re.search(rf"{re.escape(label)}[：:]\s*([^；;]+)", detail)
    return match.group(1).strip() if match else None


def _affected_count(detail: str) -> int | None:
    match = re.search(r"共影响\s*(\d+)\s*笔|共影响\s*(\d+)\s*行", detail)
    if not match:
        return None
    return int(match.group(1) or match.group(2))


def _amount_difference(expected: str | None, actual: str | None) -> str | None:
    if expected is None or actual is None:
        return None
    try:
        return f"{abs(Decimal(expected) - Decimal(actual)):,.2f}"
    except (InvalidOperation, ValueError):
        return None


def describe_review_issue(task: dict) -> dict:
    """将系统校验代码翻译为办案人员可直接理解的说明，原始计算依据仍保留。"""
    issue_type = str(task.get("issue_type") or "")
    detail = str(task.get("issue_detail") or "").strip()
    tx = task.get("transaction") or {}
    affected = _affected_count(detail)
    account = _detail_value(detail, "账户") or tx.get("account_number") or "当前账户"

    if issue_type == "BALANCE_SERIES_UNRELIABLE":
        hit_rate = _detail_value(detail, "流水实际余额")
        match = re.search(r"连续公式命中率\s*([\d.]+%)", hit_rate or detail)
        hit_rate = match.group(1) if match else hit_rate
        count_text = f"系统合并发现 {affected} 笔相同问题。" if affected and affected > 1 else ""
        rate_text = f"相邻交易中约有 {hit_rate} 能够按余额接上。" if hit_rate else "多笔相邻交易的余额无法稳定接上。"
        return {
            "issue_title": "该账户的余额记录不够连续",
            "issue_summary": f"{account} 的{rate_text}{count_text}这通常是流水缺页、银行未提供中间余额，或同一时间多笔交易顺序不明确造成的。",
            "review_suggestion": "请先检查原始流水是否完整、是否有缺页或重复页。如果原始材料完整且银行本身未提供连续余额，可标记为误报。",
            "technical_detail": detail,
        }

    if issue_type == "BALANCE_CONTINUITY":
        expected = _detail_value(detail, "系统计算值")
        actual = _detail_value(detail, "流水实际余额") or (str(tx.get("balance")) if tx.get("balance") is not None else None)
        difference = _amount_difference(expected, actual)
        if expected is not None and actual is not None:
            summary = f"按上一笔余额和本笔收支计算，本笔交易后余额应为 {expected} 元，但流水显示为 {actual} 元"
            if difference:
                summary += f"，相差 {difference} 元"
            summary += "。"
        else:
            summary = "按上一笔余额和本笔收支计算，本笔交易后的余额对不上。"
        if actual in {"0", "0.0", "0.00"}:
            summary += " 本笔余额显示为 0.00，也可能是银行未导出该笔余额，不一定是交易金额错误。"
        return {
            "issue_title": "这笔交易后的余额与前后记录对不上",
            "issue_summary": summary,
            "review_suggestion": "请对照原始流水，核对本笔的收入、支出和余额，并检查前后是否缺少交易。",
            "technical_detail": detail,
        }

    if issue_type == "DIRECTION_CONFLICT":
        return {
            "issue_title": "这笔交易的收入、支出方向可能识别反了",
            "issue_summary": "流水中的交易类型与借贷标志指向不一致，而余额变化也无法帮助确定正确方向。",
            "review_suggestion": "请查看原始文件中的借贷标志和交易类型，确认这笔钱是转入还是转出。",
            "technical_detail": detail,
        }

    if issue_type == "LOW_CONFIDENCE":
        confidence = task.get("confidence")
        confidence_text = f"系统识别把握约为 {float(confidence):.0%}。" if confidence is not None else ""
        return {
            "issue_title": "部分字段的识别把握不足",
            "issue_summary": f"{confidence_text}可能是原始单元格为空、文字格式特殊，或扫描图像不够清晰。",
            "review_suggestion": "请对照原始材料，重点核对日期、金额、余额和账号。",
            "technical_detail": detail,
        }

    if issue_type in {"PARSE_ERROR", "ROW_PARSE_ERROR"}:
        count_text = f"共影响 {affected} 行。" if affected else ""
        return {
            "issue_title": "原始流水有部分内容未能完整识别",
            "issue_summary": f"{count_text}这些行可能存在合并单元格、换行、空值或金额格式异常。",
            "review_suggestion": "请打开原始文件核对示例行；如果是固定版式问题，建议更新该银行模板后重新解析。",
            "technical_detail": detail,
        }

    return {
        "issue_title": "这项内容需要人工核对",
        "issue_summary": detail.split("；", 1)[0] if detail else "系统无法自动确定该字段是否正确。",
        "review_suggestion": "请对照原始文件确认后，选择通过、修改或误报。",
        "technical_detail": detail,
    }
