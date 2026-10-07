import re

from app.db.duckdb import get_duckdb_connection
from app.services.analysis_scope_service import ANALYSIS_STATUSES


class NaturalLanguageQueryService:
    def interpret(self, text: str) -> dict:
        names = re.findall(r"(?:与|向|收到|转给)([一-龥]{2,20}?)(?:交易|资金|转账|的)", text)
        if not names:
            names = re.findall(r"(?:查询|查找)([一-龥]{2,20}?)(?:收到|转给|交易)", text)
        amount_match = re.search(r"(?:累计金额|交易金额|金额)\s*(?:超过|大于|不少于)?\s*([0-9]+(?:\.[0-9]+)?)(万|元)?", text)
        if not amount_match:
            amount_match = re.search(r"(?:超过|大于|不少于)\s*([0-9]+(?:\.[0-9]+)?)(万|元)(?!次)", text)
        count_match = re.search(r"(?:超过|大于)([0-9]+)次", text)
        days_match = re.search(r"([0-9]+)(?:天|日)内", text)
        direction = "income" if any(word in text for word in ("收到", "收取", "转入")) else "expense" if any(word in text for word in ("转给", "转出", "支付")) else None
        amount = float(amount_match.group(1)) if amount_match else None
        if amount_match and amount_match.group(2) == "万": amount *= 10000
        sequence = re.search(r"([一-龥某]{2,8}?)收到([一-龥某]{2,8}?)(?:资金)?后[^。；]{0,30}?([0-9]+)(?:天|日)内转给([一-龥某]{2,8}?)(?:的|。|；|$)", text)
        excluded = re.findall(r"排除(?:与)?([一-龥某]{2,20})", text)
        conditions = {"entities": list(dict.fromkeys(names)), "direction": direction, "min_amount": amount, "min_count": int(count_match.group(1)) if count_match else None, "time_window_days": int(days_match.group(1)) if days_match else None, "exclude_entities": excluded}
        if sequence:
            conditions["sequence"] = {"recipient": sequence.group(1), "sender": sequence.group(2), "window_days": int(sequence.group(3)), "next_recipient": sequence.group(4)}
        return {"original_text": text, "conditions": conditions, "needs_confirmation": True}

    def execute(self, project_id: str, conditions: dict) -> dict:
        if conditions.get("sequence"):
            return self._execute_sequence(project_id, conditions)
        where = ["project_id = ?", "verification_status IN (?, ?)"]
        params: list = [project_id, *ANALYSIS_STATUSES]
        entities = conditions.get("entities") or []
        if entities:
            where.append("(" + " OR ".join("counterparty_name ILIKE ? OR account_name ILIKE ?" for _ in entities) + ")")
            for entity in entities: params.extend([f"%{entity}%", f"%{entity}%"])
        direction = conditions.get("direction")
        if direction == "income": where.append("COALESCE(income_amount, 0) > 0")
        elif direction == "expense": where.append("COALESCE(expense_amount, 0) > 0")
        if conditions.get("min_amount") is not None:
            where.append("GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) >= ?")
            params.append(float(conditions["min_amount"]))
        for entity in conditions.get("exclude_entities") or []:
            where.append("COALESCE(counterparty_name, '') NOT ILIKE ?")
            params.append(f"%{entity}%")
        min_count = conditions.get("min_count")
        if min_count:
            where.append("COALESCE(counterparty_name, '') IN (SELECT COALESCE(counterparty_name, '') FROM transactions WHERE project_id = ? AND verification_status IN (?, ?) GROUP BY COALESCE(counterparty_name, '') HAVING COUNT(*) > ?)")
            params.extend([project_id, *ANALYSIS_STATUSES, int(min_count)])
        sql_where = " AND ".join(where)
        with get_duckdb_connection() as conn:
            rows = conn.execute(f"""SELECT transaction_id, transaction_date, account_name, account_number, income_amount, expense_amount,
                counterparty_name, counterparty_account, counterparty_bank, transaction_summary, source_file_id, source_page, source_row
                FROM transactions WHERE {sql_where} ORDER BY transaction_date DESC NULLS LAST, source_row DESC LIMIT 500""", params).fetchall()
            columns = [item[0] for item in conn.description]
        items = [dict(zip(columns, row)) for row in rows]
        return {"conditions": conditions, "count": len(items), "items": items, "coverage_notice": "结果仅覆盖当前项目已导入且已通过校验的流水。"}

    def _execute_sequence(self, project_id: str, conditions: dict) -> dict:
        sequence = conditions["sequence"]
        with get_duckdb_connection() as conn:
            rows = conn.execute("""SELECT out.transaction_id, out.transaction_date, out.account_name, out.account_number, out.income_amount, out.expense_amount,
                out.counterparty_name, out.counterparty_account, out.counterparty_bank, out.transaction_summary, out.source_file_id, out.source_page, out.source_row,
                inc.transaction_id AS source_transaction_id, inc.transaction_date AS source_date
                FROM transactions inc JOIN transactions out ON out.project_id = inc.project_id AND COALESCE(out.account_number,'') = COALESCE(inc.account_number,'')
                WHERE inc.project_id=? AND inc.verification_status IN (?,?) AND out.verification_status IN (?,?)
                  AND inc.income_amount > 0 AND out.expense_amount > 0
                  AND inc.account_name ILIKE ? AND inc.counterparty_name ILIKE ? AND out.counterparty_name ILIKE ?
                  AND out.transaction_date >= inc.transaction_date AND out.transaction_date <= inc.transaction_date + INTERVAL (? || ' days')
                ORDER BY out.transaction_date DESC, out.source_row DESC LIMIT 500""", [project_id,*ANALYSIS_STATUSES,*ANALYSIS_STATUSES, f"%{sequence['recipient']}%", f"%{sequence['sender']}%", f"%{sequence['next_recipient']}%", str(sequence['window_days'])]).fetchall()
            columns = [item[0] for item in conn.description]
        return {"conditions": conditions, "count": len(rows), "items": [dict(zip(columns, row)) for row in rows], "coverage_notice": "序列追踪仅覆盖当前项目已导入且已通过校验的同账户流水，未导入账户属于分析盲区。"}


nl_query_service = NaturalLanguageQueryService()
