from datetime import date

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.models.special_fund import SpecialFundAnomaly
from app.services.account_identity_service import account_identity_service
from app.services.special_fund_context_service import special_fund_context_service


class SpecialFundContextMatcher:
    """把专项资金事实与人工确认的项目/批次关联，并保留逐项匹配依据。"""

    MINIMUM_SCORE = 30.0
    AMBIGUITY_MARGIN = 10.0

    def match(self, project_id: str, anomaly: SpecialFundAnomaly) -> dict | None:
        contexts = [item for item in special_fund_context_service.list(project_id) if item.get("verification_status") != "excluded"]
        if not contexts or not anomaly.involved_transactions:
            return None
        transactions = self._transactions(project_id, anomaly.involved_transactions)
        account_numbers = self._account_numbers(project_id)
        candidates = []
        for context in contexts:
            score, reasons, evidence = self._score(
                context, transactions, account_numbers, anomaly.total_amount
            )
            candidates.append({
                "id": context["id"],
                "name": context["fund_program_name"],
                "score": score,
                "confidence": min(score / 100.0, 1.0),
                "reasons": reasons,
                "identity_strength": evidence["identity_strength"],
            })
        candidates.sort(key=lambda item: (item["score"], item["identity_strength"]), reverse=True)
        best = candidates[0] if candidates else None
        if not best or best["score"] < self.MINIMUM_SCORE or best["identity_strength"] <= 0:
            return None
        if len(candidates) > 1:
            second = candidates[1]
            if (
                best["score"] - second["score"] < self.AMBIGUITY_MARGIN
                and best["identity_strength"] <= second["identity_strength"]
            ):
                return None
        return {key: value for key, value in best.items() if key != "identity_strength"}

    def apply(self, project_id: str, anomaly: SpecialFundAnomaly) -> SpecialFundAnomaly:
        from dataclasses import replace

        matched = self.match(project_id, anomaly)
        if not matched:
            return anomaly
        return replace(
            anomaly,
            special_fund_program_id=matched["id"],
            special_fund_program_name=matched["name"],
            fund_context_confidence=round(matched["confidence"], 4),
            fund_context_reasons=matched["reasons"],
        )

    @staticmethod
    def _transactions(project_id: str, transaction_ids: list[str]) -> list[dict]:
        unique_ids = list(dict.fromkeys(transaction_ids))
        if not unique_ids:
            return []
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT transaction_id, account_number, counterparty_account,
                            counterparty_name, transaction_date, income_amount, expense_amount
                     FROM transactions
                     WHERE project_id = ? AND transaction_id IN ({','.join('?' for _ in unique_ids)})""",
                [project_id, *unique_ids],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    @staticmethod
    def _account_numbers(project_id: str) -> dict[str, set[str]]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                "SELECT id, account_number, card_number FROM project_accounts WHERE project_id = ?",
                (project_id,),
            ).fetchall()
        result = {}
        for row in rows:
            values = {
                account_identity_service.normalize_number(row["account_number"]),
                account_identity_service.normalize_number(row["card_number"]),
            }
            result[row["id"]] = {value for value in values if value}
        return result

    @staticmethod
    def _score(
        context: dict,
        transactions: list[dict],
        account_numbers: dict[str, set[str]],
        anomaly_amount: float,
    ) -> tuple[float, list[str], dict]:
        score = 0.0
        reasons: list[str] = []
        identity_strength = 0
        receiving = account_numbers.get(str(context.get("receiving_account_id") or ""), set())
        disbursing = account_numbers.get(str(context.get("disbursement_account_id") or ""), set())
        transaction_accounts = {
            account_identity_service.normalize_number(item.get("account_number")) for item in transactions
        }
        counterpart_accounts = {
            account_identity_service.normalize_number(item.get("counterparty_account")) for item in transactions
        }
        if receiving and receiving & transaction_accounts:
            score += 45
            identity_strength += 3
            reasons.append("事实涉及的收款账户与项目登记账户一致")
        if disbursing and disbursing & counterpart_accounts:
            score += 35
            identity_strength += 3
            reasons.append("流水付款账户与项目登记拨款账户一致")

        payment_date = SpecialFundContextMatcher._date(context.get("payment_date") or context.get("allocation_date"))
        transaction_dates = [SpecialFundContextMatcher._date(item.get("transaction_date")) for item in transactions]
        distances = [abs((item - payment_date).days) for item in transaction_dates if item and payment_date]
        if distances and min(distances) <= 7:
            score += 20
            reasons.append("交易日期与登记支付日期相差不超过7天")
        elif distances and min(distances) <= 30:
            score += 10
            reasons.append("交易日期与登记支付日期相差不超过30天")

        expected_amount = float(context.get("paid_amount") or context.get("allocation_amount") or 0)
        if expected_amount > 0 and anomaly_amount > 0:
            ratio = abs(expected_amount - anomaly_amount) / max(expected_amount, anomaly_amount)
            if ratio <= 0.05:
                score += 20
                reasons.append("涉及金额与登记支付金额相差不超过5%")
            elif ratio <= 0.20:
                score += 10
                reasons.append("涉及金额与登记支付金额相差不超过20%")

        source = str(context.get("fund_source") or "").strip()
        names = " ".join(
            str(item.get("counterparty_name") or "").strip()
            for item in transactions
            if str(item.get("counterparty_name") or "").strip()
        )
        if source and names and (source in names or names in source):
            score += 15
            identity_strength += 1
            reasons.append("流水付款方名称与登记资金来源一致")
        return score, reasons, {"identity_strength": identity_strength}

    @staticmethod
    def _date(value) -> date | None:
        if isinstance(value, date):
            return value
        text = str(value or "")[:10]
        try:
            return date.fromisoformat(text)
        except ValueError:
            return None


special_fund_context_matcher = SpecialFundContextMatcher()
