import hashlib
import json
from threading import local
from uuid import uuid4

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.services.analysis_scope_service import ANALYSIS_STATUSES
from app.services.log_service import write_operation_log


DEFAULT_RISK_PARAMS = {
    "quick_in_out_min_amount": 50000,
    "quick_in_out_window_days": 3,
    "quick_in_out_out_ratio": 0.8,
    "supporting_transfer_min_amount": 1000,
    "scatter_min_in_count": 3,
    "scatter_total_income": 50000,
    "scatter_window_days": 7,
    "scatter_out_ratio": 0.8,
    "integer_min_amount": 50000,
    "integer_min_count": 4,
    "periodic_min_count": 4,
    "periodic_tolerance": 0.01,
    "periodic_min_amount": 10000,
    "dormant_days": 90,
    "sudden_active_min_count": 3,
    "sudden_active_min_total": 10000,
    "split_threshold": 50000,
    "split_min_count": 3,
    "zero_balance_threshold": 100,
    "zero_balance_min_expense": 10000,
    "batch_counterparty_min_count": 5,
    "batch_total_amount": 50000,
    "same_day_cash_min_amount": 5000,
    "robust_z_threshold": 6.0,
    "robust_min_amount": 10000,
    "fan_counterparty_min_count": 5,
    "fan_window_days": 1,
    "fan_total_amount": 50000,
    "return_flow_min_amount": 10000,
    "return_flow_window_days": 7,
    "return_flow_ratio": 0.6,
}

ROUTINE_PERIODIC_PATTERN = "工资|薪酬|社保|公积金|房贷|贷款扣款|水费|电费|燃气|通信|话费|物业|保险|利息|理财"


class RiskService:
    def __init__(self) -> None:
        # 风险扫描可能同时处理不同项目，运行期缓存必须按执行线程隔离。
        self._run_state = local()

    def update_review(self, project_id: str, risk_id: str, status: str, conclusion: str | None = None) -> dict | None:
        if status not in {"pending", "reviewed", "excluded"}:
            raise ValueError("风险核查状态无效")
        with get_duckdb_connection() as conn:
            detail = conn.execute(
                """SELECT rule_code, involved_accounts_json, involved_counterparties_json
                   FROM risk_clues WHERE id = ? AND project_id = ?""",
                [risk_id, project_id],
            ).fetchone()
            conn.execute("UPDATE risk_clues SET review_status = ?, review_conclusion = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND project_id = ?", [status, conclusion, risk_id, project_id])
            row = conn.execute("SELECT id, review_status, review_conclusion FROM risk_clues WHERE id = ? AND project_id = ?", [risk_id, project_id]).fetchone()
        if row and detail:
            # 旧版会把排除扩大到同规则、同账户和同对手的所有未来交易。
            # 新版由完整证据指纹继承状态，因此移除旧模式屏蔽，避免新增证据被静默忽略。
            accounts = self._identifier_list(self._parse_json(detail[1], []))
            counterparties = self._identifier_list(self._parse_json(detail[2], []))
            fingerprint = self._fingerprint(detail[0], accounts, counterparties)
            with get_sqlite_connection() as conn:
                conn.execute(
                    "DELETE FROM risk_suppressions WHERE project_id = ? AND fingerprint = ?",
                    (project_id, fingerprint),
                )
            write_operation_log(
                project_id=project_id,
                user_id=None,
                action_type="CLUE_REVIEWED",
                target_type="risk_clue",
                target_id=risk_id,
                detail={"rule_code": detail[0], "review_status": status, "has_conclusion": bool(conclusion)},
            )
        return dict(zip(["id", "review_status", "review_conclusion"], row)) if row else None

    @staticmethod
    def _fingerprint(rule_code: str, accounts: list[str], counterparties: list[str]) -> str:
        normalized_accounts = RiskService._identifier_list(accounts)
        normalized_counterparties = RiskService._identifier_list(counterparties)
        return f"{rule_code}:{'|'.join(sorted(normalized_accounts))}:{'|'.join(sorted(normalized_counterparties))}"

    def _is_suppressed(self, project_id: str, rule_code: str, accounts: list[str], counterparties: list[str]) -> bool:
        fingerprint = self._fingerprint(rule_code, accounts, counterparties)
        with get_sqlite_connection() as conn:
            return bool(conn.execute("SELECT 1 FROM risk_suppressions WHERE project_id = ? AND fingerprint = ?", (project_id, fingerprint)).fetchone())

    @staticmethod
    def _review_fingerprint(
        rule_code: str,
        accounts: list[str],
        counterparties: list[str],
        transactions: list[str],
    ) -> str:
        payload = {
            "rule_code": rule_code,
            "accounts": sorted(set(RiskService._identifier_list(accounts))),
            "counterparties": sorted(set(RiskService._identifier_list(counterparties))),
            "transactions": sorted(set(RiskService._identifier_list(transactions))),
        }
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _load_review_states(self, project_id: str) -> dict[str, dict]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, rule_code, involved_accounts_json, involved_counterparties_json,
                       involved_transactions_json, review_status, review_conclusion, created_at
                FROM risk_clues
                WHERE project_id = ? AND review_status <> 'pending'
                """,
                [project_id],
            ).fetchall()
        states: dict[str, dict] = {}
        for row in rows:
            fingerprint = self._review_fingerprint(
                row[1],
                self._identifier_list(self._parse_json(row[2], [])),
                self._identifier_list(self._parse_json(row[3], [])),
                self._identifier_list(self._parse_json(row[4], [])),
            )
            states[fingerprint] = {
                "id": row[0],
                "review_status": row[5],
                "review_conclusion": row[6],
                "created_at": row[7],
            }
        return states

    def run_rules(self, project_id: str, params: dict | None = None) -> dict:
        rule_params = {**DEFAULT_RISK_PARAMS, **(params or {})}
        with get_sqlite_connection() as conn:
            suppression_cache = {
                row[0]
                for row in conn.execute(
                    "SELECT fingerprint FROM risk_suppressions WHERE project_id = ?", (project_id,)
                ).fetchall()
            }
        self._run_state.suppression_cache = suppression_cache
        self._run_state.review_states = self._load_review_states(project_id)
        self._run_state.pending_risks = []
        try:
            quick_count = self._run_quick_in_out(project_id, rule_params)
            scatter_count = self._run_scatter_in_concentrated_out(project_id, rule_params)
            integer_count = self._run_high_frequency_integer(project_id, rule_params)
            periodic_count = self._run_periodic_transactions(project_id, rule_params)
            sudden_count = self._run_sudden_active(project_id, rule_params)
            split_count = self._run_split_transactions(project_id, rule_params)
            zero_count = self._run_rapid_zero_balance(project_id, rule_params)
            batch_count = self._run_batch_counterparty_transfers(project_id, rule_params)
            cash_count = self._run_same_day_cash_in_out(project_id, rule_params)
            test_count = self._run_small_test_then_large(project_id, rule_params)
            robust_count = self._run_robust_amount_anomaly(project_id, rule_params)
            fan_count = self._run_fan_in_out(project_id, rule_params)
            return_count = self._run_return_flow(project_id, rule_params)
            public_fund_count = self._run_public_fund_attention(project_id, rule_params)
            total = self._flush_pending_risks(project_id)
        finally:
            for name in ("suppression_cache", "review_states", "pending_risks"):
                if hasattr(self._run_state, name):
                    delattr(self._run_state, name)
        from app.services.algorithm_service import algorithm_service
        profile_result = algorithm_service.build_profiles(project_id)
        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="run_risk_rules",
            target_type="project",
            target_id=project_id,
            detail={"params": rule_params, "risk_count": total},
        )
        return {
            "risk_count": total,
            "quick_in_out_count": quick_count,
            "scatter_in_out_count": scatter_count,
            "integer_count": integer_count,
            "periodic_count": periodic_count,
            "sudden_active_count": sudden_count,
            "split_transaction_count": split_count,
            "rapid_zero_balance_count": zero_count,
            "batch_counterparty_count": batch_count,
            "same_day_cash_count": cash_count,
            "test_then_large_count": test_count,
            "robust_amount_anomaly_count": robust_count,
            "fan_in_out_count": fan_count,
            "return_flow_count": return_count,
            "public_fund_attention_count": public_fund_count,
            "profile_count": profile_result["account_count"],
            "feature_version": profile_result["feature_version"],
            "params": rule_params,
        }

    def list_risks(self, project_id: str, summary: bool = False) -> list[dict]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT id, project_id, rule_code, rule_name, risk_level, confidence,
                       involved_accounts_json, involved_counterparties_json,
                       involved_transactions_json, rule_params_json, calculation_detail_json,
                       review_status, review_conclusion, created_at, updated_at
                FROM risk_clues
                WHERE project_id = ?
                ORDER BY created_at DESC
                """,
                [project_id],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        risks = [dict(zip(columns, row)) for row in rows]
        for risk in risks:
            for key in (
                "involved_accounts_json",
                "involved_counterparties_json",
                "involved_transactions_json",
            ):
                risk[key.replace("_json", "")] = self._identifier_list(
                    self._parse_json(risk.get(key), [])
                )
            for key in ("rule_params_json", "calculation_detail_json"):
                risk[key.replace("_json", "")] = self._as_dict(
                    self._parse_json(risk.get(key), {})
                )
            # 统一结果页的兼容默认值。历史风险仍保留原表结构，不在读取时伪造增强结论。
            risk.setdefault("analysis_mode", "DEFAULT_ANALYSIS")
            risk.setdefault("enhancement_applied", False)
            risk.setdefault("main_subject_id", None)
            risk.setdefault("scenario_id", None)
            risk.setdefault("source_engine", "EXISTING_DEFAULT_ENGINE")
            risk.setdefault("source_rule_ids", [risk["rule_code"]])
            risk.setdefault("legacy_result_ids", [])
            risk.setdefault("enhanced_scenarios", [])
            risk.setdefault("profile_version", None)
        # 兼容旧版已生成的重复线索：查看时按“账户+规则+对手”聚合，不破坏原审计记录。
        merged: dict[tuple[str, str, str], dict] = {}
        level_rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        for risk in risks:
            key = (
                risk["rule_code"],
                "|".join(sorted(risk["involved_accounts"])),
                "|".join(sorted(risk["involved_counterparties"])),
            )
            if key not in merged:
                risk["calculation_detail"].setdefault("occurrence_count", 1)
                merged[key] = risk
                continue
            target = merged[key]
            target["involved_transactions"] = list(dict.fromkeys([
                *target["involved_transactions"], *risk["involved_transactions"]
            ]))[:500]
            detail = target["calculation_detail"]
            detail["occurrence_count"] = int(detail.get("occurrence_count", 1)) + int(risk["calculation_detail"].get("occurrence_count", 1))
            detail["trigger"] = f"同一账户共出现{detail['occurrence_count']}次相同模式，已合并展示"
            if level_rank.get(risk["risk_level"], 0) > level_rank.get(target["risk_level"], 0):
                target["risk_level"] = risk["risk_level"]
            target["confidence"] = max(self._as_float(target["confidence"]), self._as_float(risk["confidence"]))
        result = list(merged.values())
        return [self._risk_summary(item) for item in result] if summary else result

    def get_risk(self, project_id: str, risk_id: str) -> dict | None:
        return next(
            (item for item in self.list_risks(project_id) if str(item.get("id")) == str(risk_id)),
            None,
        )

    @staticmethod
    def _risk_summary(item: dict) -> dict:
        detail = item.get("calculation_detail")
        detail = detail if isinstance(detail, dict) else {}
        summary_detail_keys = (
            "trigger", "income_amount", "out_amount", "payer_count",
            "window_days", "notice", "occurrence_count",
        )
        transactions = RiskService._identifier_list(item.get("involved_transactions"))
        return {
            "id": item.get("id"),
            "project_id": item.get("project_id"),
            "rule_code": item.get("rule_code"),
            "rule_name": item.get("rule_name"),
            "risk_level": item.get("risk_level"),
            "confidence": item.get("confidence"),
            "involved_accounts": RiskService._identifier_list(item.get("involved_accounts")),
            "involved_counterparties": RiskService._identifier_list(item.get("involved_counterparties")),
            "involved_transactions": [],
            "involved_transaction_count": len(transactions),
            "rule_params": {},
            "calculation_detail": {
                key: detail[key] for key in summary_detail_keys if key in detail
            },
            "review_status": item.get("review_status"),
            "review_conclusion": item.get("review_conclusion"),
            "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at"),
            "analysis_mode": item.get("analysis_mode", "DEFAULT_ANALYSIS"),
            "enhancement_applied": item.get("enhancement_applied", False),
            "main_subject_id": item.get("main_subject_id"),
            "scenario_id": item.get("scenario_id"),
            "source_engine": item.get("source_engine", "EXISTING_DEFAULT_ENGINE"),
        }

    @staticmethod
    def _parse_json(value, default):
        if value is None or value == "":
            return default
        if not isinstance(value, str):
            return value
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return default

    @staticmethod
    def _as_list(value) -> list:
        if value is None or value == "":
            return []
        return value if isinstance(value, list) else [value]

    @staticmethod
    def _identifier_list(value) -> list[str]:
        result = []
        for item in RiskService._as_list(value):
            if not isinstance(item, (str, int, float)):
                continue
            normalized = str(item).strip()
            if normalized and normalized not in result:
                result.append(normalized)
        return result

    @staticmethod
    def _as_dict(value) -> dict:
        return value if isinstance(value, dict) else {}

    @staticmethod
    def _as_float(value) -> float:
        try:
            return float(value or 0)
        except (TypeError, ValueError):
            return 0.0

    def _run_quick_in_out(self, project_id: str, params: dict) -> int:
        min_amount = float(params["quick_in_out_min_amount"])
        window_days = int(params["quick_in_out_window_days"])
        ratio = float(params["quick_in_out_out_ratio"])
        supporting_min = float(params["supporting_transfer_min_amount"])
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                WITH incomes AS (
                    SELECT transaction_id, account_number, transaction_date, income_amount,
                           counterparty_name, source_file_id, source_row, transaction_time
                    FROM transactions
                    WHERE project_id = ?
                      AND verification_status IN (?, ?)
                      AND COALESCE(income_amount, 0) >= ?
                ),
                outs AS (
                    SELECT i.transaction_id AS income_tx_id,
                           i.account_number,
                           i.transaction_date AS income_date,
                           i.income_amount,
                           SUM(CASE WHEN COALESCE(t.expense_amount, 0) >= ? THEN COALESCE(t.expense_amount, 0) ELSE 0 END) AS out_amount,
                           LIST(t.transaction_id) FILTER (WHERE COALESCE(t.expense_amount, 0) >= ?) AS out_tx_ids
                    FROM incomes i
                    JOIN transactions t
                      ON t.project_id = ?
                     AND COALESCE(t.account_number, '') = COALESCE(i.account_number, '')
                     AND t.verification_status IN (?, ?)
                     AND t.transaction_date >= i.transaction_date
                     AND t.transaction_date <= i.transaction_date + INTERVAL (? || ' days')
                     AND (
                           t.transaction_date > i.transaction_date
                           OR (
                               t.transaction_date = i.transaction_date
                               AND (
                                   (t.transaction_time IS NOT NULL AND i.transaction_time IS NOT NULL AND t.transaction_time >= i.transaction_time)
                                   OR (t.source_file_id = i.source_file_id AND t.source_row > i.source_row)
                               )
                           )
                         )
                    GROUP BY i.transaction_id, i.account_number, i.transaction_date, i.income_amount
                )
                SELECT income_tx_id, account_number, income_date, income_amount, out_amount, out_tx_ids
                FROM outs
                WHERE out_amount >= income_amount * ?
                """,
                [
                    project_id,
                    *ANALYSIS_STATUSES,
                    min_amount,
                    supporting_min,
                    supporting_min,
                    project_id,
                    *ANALYSIS_STATUSES,
                    str(window_days),
                    ratio,
                ],
            ).fetchall()
        for row in rows:
            income_tx_id, account_number, income_date, income_amount, out_amount, out_tx_ids = row
            tx_ids = [income_tx_id] + [item for item in (out_tx_ids or []) if item]
            self._insert_risk(
                project_id=project_id,
                rule_code="QUICK_IN_OUT",
                rule_name="快进快出",
                risk_level="high" if float(out_amount) >= float(income_amount) else "medium",
                confidence=0.86,
                accounts=[account_number or "未识别账户"],
                counterparties=[],
                transactions=tx_ids,
                params=params,
                detail={
                    "income_date": str(income_date),
                    "income_amount": str(income_amount),
                    "out_amount": str(out_amount),
                    "window_days": window_days,
                    "trigger": f"{window_days}天内转出金额达到入账金额的{ratio:.0%}",
                },
            )
        return len(rows)

    def _run_scatter_in_concentrated_out(self, project_id: str, params: dict) -> int:
        min_count = int(params["scatter_min_in_count"])
        total_income = float(params["scatter_total_income"])
        window_days = int(params["scatter_window_days"])
        out_ratio = float(params["scatter_out_ratio"])
        supporting_min = float(params["supporting_transfer_min_amount"])
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                WITH start_dates AS (
                    SELECT DISTINCT COALESCE(account_number, '') AS account_number, transaction_date
                    FROM transactions
                    WHERE project_id = ?
                      AND verification_status IN (?, ?)
                      AND transaction_date IS NOT NULL
                ),
                windows AS (
                    SELECT d.account_number, d.transaction_date AS start_date,
                           COUNT(DISTINCT CASE WHEN COALESCE(t.income_amount, 0) > 0
                               THEN COALESCE(NULLIF(t.counterparty_account, ''), NULLIF(t.counterparty_name, '')) END) AS payer_count,
                           SUM(COALESCE(t.income_amount, 0)) AS income_amount,
                           LIST(t.transaction_id) FILTER (WHERE COALESCE(t.income_amount, 0) > 0) AS in_tx_ids
                    FROM start_dates d
                    JOIN transactions t
                      ON t.project_id = ?
                     AND COALESCE(t.account_number, '') = d.account_number
                     AND t.verification_status IN (?, ?)
                     AND t.transaction_date >= d.transaction_date
                     AND t.transaction_date <= d.transaction_date + INTERVAL (? || ' days')
                    GROUP BY d.account_number, d.transaction_date
                ),
                outs AS (
                    SELECT w.account_number, w.start_date, w.payer_count, w.income_amount, w.in_tx_ids,
                           SUM(CASE WHEN COALESCE(t.expense_amount, 0) >= ? THEN COALESCE(t.expense_amount, 0) ELSE 0 END) AS out_amount,
                           LIST(t.transaction_id) FILTER (WHERE COALESCE(t.expense_amount, 0) >= ?) AS out_tx_ids
                    FROM windows w
                    JOIN transactions t
                      ON t.project_id = ?
                     AND COALESCE(t.account_number, '') = w.account_number
                     AND t.verification_status IN (?, ?)
                     AND t.transaction_date >= w.start_date
                     AND t.transaction_date <= w.start_date + INTERVAL (? || ' days')
                    GROUP BY w.account_number, w.start_date, w.payer_count, w.income_amount, w.in_tx_ids
                )
                SELECT account_number, start_date, payer_count, income_amount, in_tx_ids, out_amount, out_tx_ids
                FROM outs
                WHERE payer_count >= ?
                  AND income_amount >= ?
                  AND out_amount >= income_amount * ?
                """,
                [
                    project_id,
                    *ANALYSIS_STATUSES,
                    project_id,
                    *ANALYSIS_STATUSES,
                    str(window_days),
                    supporting_min,
                    supporting_min,
                    project_id,
                    *ANALYSIS_STATUSES,
                    str(window_days),
                    min_count,
                    total_income,
                    out_ratio,
                ],
            ).fetchall()
        last_window_by_account: dict[str, object] = {}
        count = 0
        for row in sorted(rows, key=lambda item: (item[0] or "", item[1])):
            account_number, start_date, payer_count, income_amount, in_tx_ids, out_amount, out_tx_ids = row
            previous_start = last_window_by_account.get(account_number or "")
            if previous_start is not None and (start_date - previous_start).days <= window_days:
                continue
            last_window_by_account[account_number or ""] = start_date
            tx_ids = [item for item in (in_tx_ids or []) if item] + [item for item in (out_tx_ids or []) if item]
            self._insert_risk(
                project_id=project_id,
                rule_code="SCATTER_IN_CONCENTRATED_OUT",
                rule_name="分散转入后集中转出",
                risk_level="high",
                confidence=0.82,
                accounts=[account_number or "未识别账户"],
                counterparties=[],
                transactions=tx_ids,
                params=params,
                detail={
                    "start_date": str(start_date),
                    "payer_count": int(payer_count),
                    "income_amount": str(income_amount),
                    "out_amount": str(out_amount),
                    "window_days": window_days,
                    "trigger": f"{window_days}天内有{payer_count}个不同付款方转入，随后转出达到入账总额的{out_ratio:.0%}",
                },
            )
            count += 1
        return count

    def _run_high_frequency_integer(self, project_id: str, params: dict) -> int:
        min_amount = float(params["integer_min_amount"])
        min_count = int(params["integer_min_count"])
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT COALESCE(account_number, ''),
                       COALESCE(counterparty_name, ''),
                       CASE WHEN COALESCE(income_amount, 0) > 0 THEN 'income' ELSE 'expense' END AS direction,
                       GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) AS amount,
                       COUNT(*) AS transaction_count,
                       LIST(transaction_id) AS transaction_ids,
                       MIN(transaction_date) AS first_date,
                       MAX(transaction_date) AS last_date
                FROM transactions
                WHERE project_id = ?
                  AND verification_status IN (?, ?)
                  AND GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) >= ?
                  AND ABS(GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0))
                      - ROUND(GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) / 10000) * 10000) < 0.01
                  AND NOT REGEXP_MATCHES(COALESCE(transaction_summary, ''), ?)
                GROUP BY COALESCE(account_number, ''), COALESCE(counterparty_name, ''), direction, amount
                HAVING COUNT(*) >= ?
                """,
                [project_id, *ANALYSIS_STATUSES, min_amount, ROUTINE_PERIODIC_PATTERN, min_count],
            ).fetchall()
        for account, counterparty, direction, amount, count, tx_ids, first_date, last_date in rows:
            self._insert_risk(
                project_id=project_id,
                rule_code="HIGH_FREQUENCY_INTEGER",
                rule_name="高频大额整数交易",
                risk_level="low",
                confidence=0.78,
                accounts=[account or "未识别账户"],
                counterparties=[counterparty] if counterparty else [],
                transactions=[item for item in (tx_ids or []) if item],
                params=params,
                detail={"amount": str(amount), "direction": "转入" if direction == "income" else "转出", "transaction_count": int(count), "first_date": str(first_date), "last_date": str(last_date), "trigger": f"同方向金额为{amount}的交易重复达到{count}笔"},
            )
        return len(rows)

    def _run_periodic_transactions(self, project_id: str, params: dict) -> int:
        min_count = int(params["periodic_min_count"])
        tolerance = float(params["periodic_tolerance"])
        min_amount = float(params["periodic_min_amount"])
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT COALESCE(account_number, ''), COALESCE(counterparty_name, ''),
                       CASE WHEN COALESCE(income_amount, 0) > 0 THEN 'income' ELSE 'expense' END AS direction,
                       ROUND(GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)), 2) AS amount,
                       COUNT(*) AS transaction_count, LIST(transaction_id ORDER BY transaction_date) AS transaction_ids,
                       LIST(transaction_date ORDER BY transaction_date) AS transaction_dates,
                       MIN(transaction_date) AS first_date, MAX(transaction_date) AS last_date
                FROM transactions
                WHERE project_id = ? AND verification_status IN (?, ?)
                  AND GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) >= ?
                  AND NOT REGEXP_MATCHES(COALESCE(transaction_summary, ''), ?)
                GROUP BY COALESCE(account_number, ''), COALESCE(counterparty_name, ''), direction, amount
                HAVING COUNT(*) >= ?
                """,
                [project_id, *ANALYSIS_STATUSES, min_amount, ROUTINE_PERIODIC_PATTERN, min_count],
            ).fetchall()
        result = []
        for account, counterparty, direction, amount, count, tx_ids, transaction_dates, first_date, last_date in rows:
            if float(amount) < tolerance:
                continue
            intervals = [(transaction_dates[index] - transaction_dates[index - 1]).days for index in range(1, len(transaction_dates))]
            monthly_hits = sum(1 for days in intervals if 20 <= days <= 40)
            periodic_ratio = monthly_hits / max(len(intervals), 1)
            if periodic_ratio < 0.7:
                continue
            result.append((account, counterparty, direction, amount, count, tx_ids, first_date, last_date))
            self._insert_risk(
                project_id=project_id,
                rule_code="PERIODIC_FIXED_AMOUNT",
                rule_name="固定金额周期往来",
                risk_level="low",
                confidence=0.76,
                accounts=[account or "未识别账户"],
                counterparties=[counterparty] if counterparty else [],
                transactions=[item for item in (tx_ids or []) if item],
                params=params,
                detail={"amount": str(amount), "direction": "转入" if direction == "income" else "转出", "transaction_count": int(count), "first_date": str(first_date), "last_date": str(last_date), "monthly_interval_ratio": round(periodic_ratio, 4), "tolerance": tolerance, "trigger": f"同方向相同金额交易{count}笔，其中{periodic_ratio:.0%}的间隔接近月度周期"},
            )
        return len(result)

    def _run_sudden_active(self, project_id: str, params: dict) -> int:
        dormant_days = int(params["dormant_days"])
        min_count = int(params["sudden_active_min_count"])
        min_total = float(params["sudden_active_min_total"])
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                WITH ordered AS (
                    SELECT transaction_id, COALESCE(account_number, '') AS account_number,
                           transaction_date,
                           LAG(transaction_date) OVER (PARTITION BY COALESCE(account_number, '') ORDER BY transaction_date, source_row) AS previous_date,
                           LAG(transaction_id) OVER (PARTITION BY COALESCE(account_number, '') ORDER BY transaction_date, source_row) AS previous_transaction_id
                    FROM transactions
                    WHERE project_id = ? AND verification_status IN (?, ?) AND transaction_date IS NOT NULL
                )
                SELECT account_number, previous_date, transaction_date, previous_transaction_id, transaction_id
                FROM ordered
                WHERE previous_date IS NOT NULL
                  AND transaction_date >= previous_date + INTERVAL (? || ' days')
                """,
                [project_id, *ANALYSIS_STATUSES, str(dormant_days)],
            ).fetchall()
        count = 0
        for account, previous_date, active_date, previous_tx, active_tx in rows:
            with get_duckdb_connection() as conn:
                active_rows = conn.execute(
                    """
                    SELECT transaction_id, GREATEST(COALESCE(income_amount,0), COALESCE(expense_amount,0)) amount FROM transactions
                    WHERE project_id = ? AND COALESCE(account_number, '') = ?
                      AND verification_status IN (?, ?) AND transaction_date >= ?
                      AND transaction_date <= CAST(? AS DATE) + INTERVAL '7 days'
                    ORDER BY transaction_date, transaction_time, source_file_id, source_row
                    """,
                    [project_id, account, *ANALYSIS_STATUSES, active_date, active_date],
                ).fetchall()
            tx_ids = [previous_tx, *[row[0] for row in active_rows if row[0]]]
            active_total = sum(float(row[1] or 0) for row in active_rows)
            if len(tx_ids) - 1 < min_count:
                continue
            if active_total < min_total:
                continue
            self._insert_risk(
                project_id=project_id,
                rule_code="SUDDEN_ACTIVE_AFTER_DORMANT",
                rule_name="长期沉寂后突然活跃",
                risk_level="medium",
                confidence=0.74,
                accounts=[account or "未识别账户"],
                counterparties=[],
                transactions=tx_ids,
                params=params,
                detail={"previous_date": str(previous_date), "active_date": str(active_date), "dormant_days": dormant_days, "active_count": len(tx_ids) - 1, "active_total": round(active_total, 2), "trigger": f"沉寂{dormant_days}天后7天内交易{len(tx_ids) - 1}笔、合计{active_total:.2f}元"},
            )
            count += 1
        return count

    def _run_split_transactions(self, project_id: str, params: dict) -> int:
        threshold, min_count = float(params["split_threshold"]), int(params["split_min_count"])
        with get_duckdb_connection() as conn:
            rows = conn.execute("""SELECT COALESCE(account_number,''), transaction_date, COUNT(*), SUM(expense_amount), LIST(transaction_id)
                FROM transactions WHERE project_id=? AND verification_status IN (?,?) AND expense_amount > 0 AND expense_amount < ? AND expense_amount >= ? * 0.6
                GROUP BY 1,2 HAVING COUNT(*) >= ?""", [project_id, *ANALYSIS_STATUSES, threshold, threshold, min_count]).fetchall()
        for account, date, count, amount, ids in rows:
            self._insert_risk(project_id=project_id, rule_code="THRESHOLD_SPLIT", rule_name="接近阈值拆分交易", risk_level="high", confidence=.8, accounts=[account or "未识别账户"], counterparties=[], transactions=ids or [], params=params, detail={"date":str(date),"transaction_count":count,"total_amount":str(amount),"threshold":threshold,"trigger":f"同日{count}笔金额接近{threshold}元的支出"})
        return len(rows)

    def _run_rapid_zero_balance(self, project_id: str, params: dict) -> int:
        threshold, min_expense = float(params["zero_balance_threshold"]), float(params["zero_balance_min_expense"])
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """WITH ordered AS (
                       SELECT transaction_id, COALESCE(account_number,'') account_number, transaction_date,
                              CAST(COALESCE(income_amount,0) AS DOUBLE) income_amount,
                              CAST(COALESCE(expense_amount,0) AS DOUBLE) expense_amount,
                              CAST(balance AS DOUBLE) balance,
                              LAG(CAST(balance AS DOUBLE)) OVER (
                                  PARTITION BY COALESCE(account_number,'')
                                  ORDER BY transaction_date, transaction_time, source_file_id, source_row
                              ) previous_balance
                       FROM transactions WHERE project_id=? AND verification_status IN (?,?)
                   ), account_modes AS (
                       SELECT account_number,
                              SUM(CASE WHEN previous_balance IS NOT NULL AND ABS(balance-(previous_balance+income_amount-expense_amount)) <= 0.05 THEN 1 ELSE 0 END) asset_hits,
                              SUM(CASE WHEN previous_balance IS NOT NULL AND ABS(balance-(previous_balance+expense_amount-income_amount)) <= 0.05 THEN 1 ELSE 0 END) liability_hits
                       FROM ordered WHERE balance IS NOT NULL GROUP BY account_number
                   )
                   SELECT o.transaction_id, o.account_number, o.transaction_date, o.expense_amount, o.balance
                   FROM ordered o JOIN account_modes m USING(account_number)
                   WHERE o.expense_amount >= ? AND o.balance IS NOT NULL AND o.balance >= 0 AND o.balance <= ?
                     AND m.asset_hits >= m.liability_hits""",
                [project_id, *ANALYSIS_STATUSES, min_expense, threshold],
            ).fetchall()
        grouped: dict[str, list[tuple]] = {}
        for row in rows:
            grouped.setdefault(row[1] or "未识别账户", []).append(row)
        for account, account_rows in grouped.items():
            account_rows.sort(key=lambda item: float(item[3] or 0), reverse=True)
            self._insert_risk(project_id=project_id, rule_code="RAPID_ZERO_BALANCE", rule_name="大额支出后余额接近零", risk_level="medium", confidence=.76, accounts=[account], counterparties=[], transactions=[row[0] for row in account_rows[:20]], params=params, detail={"occurrence_count": len(account_rows), "largest_expense": str(account_rows[0][3]), "minimum_expense": min_expense, "trigger":f"该普通存款账户有{len(account_rows)}次大额支出后余额低于{threshold}元"})
        return len(grouped)

    def _run_batch_counterparty_transfers(self, project_id: str, params: dict) -> int:
        min_count = int(params["batch_counterparty_min_count"])
        min_total = float(params["batch_total_amount"])
        with get_duckdb_connection() as conn:
            rows = conn.execute("""SELECT COALESCE(account_number,''), transaction_date, COUNT(DISTINCT NULLIF(counterparty_name,'')), SUM(expense_amount), LIST(transaction_id)
                FROM transactions WHERE project_id=? AND verification_status IN (?,?) AND expense_amount>=?
                  AND COALESCE(transaction_summary,'') NOT ILIKE '%消费%'
                  AND COALESCE(transaction_summary,'') NOT ILIKE '%商户%'
                GROUP BY 1,2 HAVING COUNT(DISTINCT NULLIF(counterparty_name,'')) >= ? AND SUM(expense_amount) >= ?""", [project_id,*ANALYSIS_STATUSES,params["supporting_transfer_min_amount"],min_count,min_total]).fetchall()
        for account,date,count,amount,ids in rows:
            self._insert_risk(project_id=project_id, rule_code="BATCH_DISBURSEMENT", rule_name="同一账户向多人批量转出", risk_level="medium", confidence=.76, accounts=[account or "未识别账户"], counterparties=[], transactions=ids or [], params=params, detail={"date":str(date),"counterparty_count":count,"total_amount":str(amount),"trigger":f"同日向{count}名交易对手转出"})
        return len(rows)

    def _run_same_day_cash_in_out(self, project_id: str, params: dict) -> int:
        min_amount = float(params["same_day_cash_min_amount"])
        with get_duckdb_connection() as conn:
            rows = conn.execute("""SELECT COALESCE(account_number,''), transaction_date, LIST(transaction_id), SUM(income_amount), SUM(expense_amount)
                FROM transactions WHERE project_id=? AND verification_status IN (?,?) AND (transaction_summary ILIKE '%现金%' OR transaction_summary ILIKE '%取现%' OR transaction_summary ILIKE '%存现%')
                GROUP BY 1,2 HAVING SUM(income_amount)>=? AND SUM(expense_amount)>=?""", [project_id,*ANALYSIS_STATUSES,min_amount,min_amount]).fetchall()
        for account,date,ids,income,expense in rows:
            self._insert_risk(project_id=project_id, rule_code="SAME_DAY_CASH_IN_OUT", rule_name="同日大额现金存取", risk_level="medium", confidence=.7, accounts=[account or "未识别账户"], counterparties=[], transactions=ids or [], params=params, detail={"date":str(date),"income":str(income),"expense":str(expense),"trigger":f"同日现金存入和取现金额均不低于{min_amount}元"})
        return len(rows)

    def _run_small_test_then_large(self, project_id: str, params: dict) -> int:
        with get_duckdb_connection() as conn:
            rows = conn.execute("""WITH base AS (
                    SELECT transaction_id, COALESCE(account_number,'') account,
                           COALESCE(NULLIF(counterparty_account,''), NULLIF(counterparty_name,'')) cp,
                           transaction_date, transaction_time, source_file_id, source_row,
                           CASE WHEN COALESCE(income_amount,0)>0 THEN 'income' ELSE 'expense' END direction,
                           GREATEST(COALESCE(income_amount,0),COALESCE(expense_amount,0)) amount
                    FROM transactions WHERE project_id=? AND verification_status IN (?,?)
                      AND GREATEST(COALESCE(income_amount,0),COALESCE(expense_amount,0)) > 0
                ), ordered AS (
                    SELECT *,
                      LAG(transaction_id) OVER(PARTITION BY account,cp,direction ORDER BY transaction_date,transaction_time,source_file_id,source_row) prev_id,
                      LAG(amount) OVER(PARTITION BY account,cp,direction ORDER BY transaction_date,transaction_time,source_file_id,source_row) prev_amount,
                      LAG(transaction_date) OVER(PARTITION BY account,cp,direction ORDER BY transaction_date,transaction_time,source_file_id,source_row) prev_date
                    FROM base WHERE cp IS NOT NULL
                )
                SELECT transaction_id,prev_id,account,cp,transaction_date,prev_amount,amount,direction,prev_date
                FROM ordered WHERE prev_amount>0 AND prev_amount<=1000 AND amount>=50000
                  AND transaction_date <= prev_date + INTERVAL '7 days'""", [project_id,*ANALYSIS_STATUSES]).fetchall()
        for tx_id,prev_id,account,cp,date,small,large,direction,prev_date in rows:
            direction_label = "转入" if direction == "income" else "转出"
            self._insert_risk(project_id=project_id, rule_code="TEST_THEN_LARGE", rule_name="小额交易后短期大额交易", risk_level="high", confidence=.8, accounts=[account or "未识别账户"], counterparties=[cp] if cp else [], transactions=[prev_id,tx_id], params=params, detail={"date":str(date),"previous_date":str(prev_date),"test_amount":str(small),"large_amount":str(large),"direction":direction_label,"trigger":f"同一交易对手先发生小额{direction_label}，7天内又发生大额{direction_label}"})
        return len(rows)

    def _run_robust_amount_anomaly(self, project_id: str, params: dict) -> int:
        threshold = float(params["robust_z_threshold"])
        min_amount = float(params["robust_min_amount"])
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """WITH base AS (
                       SELECT transaction_id, COALESCE(account_number, '') account_number,
                              transaction_date, counterparty_name,
                              CASE WHEN COALESCE(income_amount, 0) > 0 THEN 'income' ELSE 'expense' END direction,
                              CAST(GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) AS DOUBLE) amount
                       FROM transactions WHERE project_id = ? AND verification_status IN (?, ?)
                         AND GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) > 0
                   ), centers AS (
                       SELECT account_number, direction, MEDIAN(amount) center, COUNT(*) sample_count FROM base GROUP BY account_number, direction
                   ), deviations AS (
                       SELECT b.*, c.center, c.sample_count, ABS(b.amount - c.center) deviation FROM base b JOIN centers c USING(account_number, direction)
                   ), baselines AS (
                       SELECT account_number, direction, MEDIAN(deviation) mad, MAX(sample_count) sample_count FROM deviations GROUP BY account_number, direction
                   )
                   SELECT d.transaction_id, d.account_number, d.transaction_date, d.counterparty_name,
                          d.direction, d.amount, d.center, b.mad,
                          ABS(d.amount-d.center)/(1.4826*b.mad) robust_z
                   FROM deviations d JOIN baselines b USING(account_number, direction)
                   WHERE b.sample_count >= 30 AND b.mad > 0
                     AND d.amount >= GREATEST(?, d.center * 3)
                     AND ABS(d.amount-d.center)/(1.4826*b.mad) >= ?""",
                [project_id, *ANALYSIS_STATUSES, min_amount, threshold],
            ).fetchall()
        # 金额异常是账户行为，不逐笔生成几百条线索；每个账户汇总成一条并保留最明显的交易。
        selected: dict[str, list[tuple]] = {}
        for row in sorted(rows, key=lambda item: float(item[8]), reverse=True):
            if len(selected.setdefault(row[1], [])) < 20:
                selected[row[1]].append(row)
        for account, account_rows in selected.items():
            top = account_rows[0]
            tx_ids = [row[0] for row in account_rows[:10]]
            counterparties = list(dict.fromkeys(row[3] for row in account_rows if row[3]))[:10]
            max_score = float(top[8])
            direction_counts = {
                "转入": sum(1 for row in account_rows if row[4] == "income"),
                "转出": sum(1 for row in account_rows if row[4] == "expense"),
            }
            self._insert_risk(project_id=project_id, rule_code="ROBUST_AMOUNT_ANOMALY", rule_name="交易金额明显偏离同方向日常水平", risk_level="high" if max_score >= threshold * 2 else "medium", confidence=min(0.92, 0.62 + max_score / 60), accounts=[account or "未识别账户"], counterparties=counterparties, transactions=tx_ids, params=params, detail={"occurrence_count": len(account_rows), "direction_counts": direction_counts, "largest_amount": round(float(top[5]), 2), "historical_median": round(float(top[6]), 2), "difference_score": round(max_score, 2), "threshold": threshold, "trigger": f"该账户至少有{len(account_rows)}笔交易金额达到同方向日常中位数3倍以上，且偏离程度超过阈值；已列出最明显的{len(tx_ids)}笔", "notice": "金额偏离只表示与该账户自身日常规律不同，不单独代表资金异常"})
        return len(selected)

    def _run_fan_in_out(self, project_id: str, params: dict) -> int:
        min_count = int(params["fan_counterparty_min_count"])
        min_total = float(params["fan_total_amount"])
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """SELECT COALESCE(account_number, ''), transaction_date,
                          COUNT(DISTINCT CASE WHEN income_amount > 0 THEN COALESCE(NULLIF(counterparty_account,''), counterparty_name) END) in_degree,
                          COUNT(DISTINCT CASE WHEN expense_amount > 0 THEN COALESCE(NULLIF(counterparty_account,''), counterparty_name) END) out_degree,
                          SUM(COALESCE(income_amount,0)), SUM(COALESCE(expense_amount,0)), LIST(transaction_id)
                   FROM transactions WHERE project_id = ? AND verification_status IN (?, ?)
                     AND GREATEST(COALESCE(income_amount,0),COALESCE(expense_amount,0)) >= ?
                     AND COALESCE(transaction_summary,'') NOT ILIKE '%消费%'
                     AND COALESCE(transaction_summary,'') NOT ILIKE '%商户%'
                   GROUP BY 1,2
                   HAVING (in_degree >= ? OR out_degree >= ?)
                      AND GREATEST(SUM(COALESCE(income_amount,0)), SUM(COALESCE(expense_amount,0))) >= ?""",
                [project_id, *ANALYSIS_STATUSES, params["supporting_transfer_min_amount"], min_count, min_count, min_total],
            ).fetchall()
        selected: dict[str, list[tuple]] = {}
        for row in sorted(rows, key=lambda item: max(int(item[2]), int(item[3])), reverse=True):
            if len(selected.setdefault(row[0], [])) < 20:
                selected[row[0]].append(row)
        kept_rows = [row for account_rows in selected.values() for row in account_rows]
        for account, date, in_degree, out_degree, income, expense, ids in kept_rows:
            if in_degree >= min_count and out_degree >= min_count:
                name, level = "短期多人转入并向多人转出", "high"
            elif in_degree >= min_count:
                name, level = "多人集中转入", "medium"
            else:
                name, level = "向多人分散转出", "medium"
            self._insert_risk(project_id=project_id, rule_code="FAN_IN_OUT", rule_name=name, risk_level=level, confidence=0.82, accounts=[account or "未识别账户"], counterparties=[], transactions=ids or [], params=params, detail={"date": str(date), "in_counterparties": int(in_degree), "out_counterparties": int(out_degree), "income_amount": str(income), "out_amount": str(expense), "threshold": min_count, "trigger": f"同日有{in_degree}个不同付款方转入、向{out_degree}个不同收款方转出"})
        return len(kept_rows)

    def _run_return_flow(self, project_id: str, params: dict) -> int:
        min_amount, window_days, ratio = float(params["return_flow_min_amount"]), int(params["return_flow_window_days"]), float(params["return_flow_ratio"])
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """WITH outgoing AS (
                       SELECT transaction_id, account_number source_account, counterparty_account target_account,
                              transaction_date source_date, transaction_time source_time,
                              source_file_id, source_row, CAST(expense_amount AS DOUBLE) source_amount
                       FROM transactions WHERE project_id = ? AND verification_status IN (?, ?)
                         AND expense_amount >= ? AND NULLIF(counterparty_account, '') IS NOT NULL
                   )
                   SELECT o.transaction_id, r.transaction_id, o.source_account, o.target_account,
                          o.source_date, r.transaction_date, o.source_amount, CAST(r.expense_amount AS DOUBLE) return_amount
                   FROM outgoing o JOIN transactions r
                     ON r.project_id = ? AND r.verification_status IN (?, ?)
                    AND r.account_number = o.target_account AND r.counterparty_account = o.source_account
                    AND r.expense_amount > 0 AND r.transaction_date >= o.source_date
                    AND r.transaction_date <= o.source_date + INTERVAL (? || ' days')
                    AND (
                          r.transaction_date > o.source_date
                          OR (
                              r.transaction_date = o.source_date
                              AND (
                                  COALESCE(r.transaction_time, '') > COALESCE(o.source_time, '')
                                  OR (COALESCE(r.transaction_time, '') = COALESCE(o.source_time, '') AND (r.source_file_id != o.source_file_id OR COALESCE(r.source_row, 0) > COALESCE(o.source_row, 0)))
                              )
                          )
                        )
                   WHERE CAST(r.expense_amount AS DOUBLE) >= o.source_amount * ?""",
                [project_id, *ANALYSIS_STATUSES, min_amount, project_id, *ANALYSIS_STATUSES, str(window_days), ratio],
            ).fetchall()
        seen = set()
        count = 0
        for out_id, return_id, source, target, out_date, return_date, amount, return_amount in rows:
            key = tuple(sorted((out_id, return_id)))
            if key in seen:
                continue
            seen.add(key)
            self._insert_risk(project_id=project_id, rule_code="RETURN_FLOW", rule_name="双向资金回流", risk_level="high", confidence=0.88, accounts=[source, target], counterparties=[], transactions=[out_id, return_id], params=params, detail={"source_date": str(out_date), "return_date": str(return_date), "source_amount": round(amount, 2), "return_amount": round(return_amount, 2), "return_ratio": round(return_amount / amount, 4), "window_days": window_days, "trigger": f"资金转出后{window_days}天内由对方账户回流，回流比例达到{return_amount / amount:.1%}"})
            count += 1
        return count

    def _run_public_fund_attention(self, project_id: str, params: dict) -> int:
        from app.services.public_fund_service import public_fund_service
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """SELECT transaction_id, COALESCE(account_number,''), transaction_date,
                           income_amount, expense_amount, counterparty_name, transaction_summary
                    FROM transactions WHERE project_id = ? AND verification_status IN (?, ?)
                      AND income_amount >= ?
                    ORDER BY income_amount DESC""",
                [project_id, *ANALYSIS_STATUSES, public_fund_service.MIN_EXPLICIT_AMOUNT],
            ).fetchall()
        matched_groups: dict[tuple[str, str, str], dict] = {}
        for row in rows:
            tx_id, account, date, income, expense, counterparty, summary = row
            matched = public_fund_service.classify({"income_amount": income, "expense_amount": expense, "counterparty_name": counterparty, "transaction_summary": summary})
            if not matched:
                continue
            key = (account or "未识别账户", counterparty or "", "、".join(sorted(matched)))
            group = matched_groups.setdefault(key, {"transactions": [], "total": 0.0, "dates": [], "matched": matched})
            group["transactions"].append(tx_id)
            group["total"] += float(income or 0)
            group["dates"].append(date)
        for (account, counterparty, _), group in list(matched_groups.items())[:300]:
            level = "medium" if group["total"] >= 50000 else "low"
            self._insert_risk(project_id=project_id, rule_code="PUBLIC_COLLECTIVE_FUND_ATTENTION", rule_name="专项/集体资金关注事项", risk_level=level, confidence=0.8, accounts=[account], counterparties=[counterparty] if counterparty else [], transactions=group["transactions"][:50], params=params, detail={"clue_nature": "资金性质关注事项", "is_illegal_conclusion": False, "transaction_count": len(group["transactions"]), "total_amount": f"{group['total']:.2f}", "first_date": str(min(group["dates"])), "last_date": str(max(group["dates"])), "direction": "转入", "matched_keywords": group["matched"], "trigger": f"有{len(group['transactions'])}笔入账带有明确的专项或集体资金信息：{'、'.join(group['matched'])}", "notice": "这里只标记资金性质，不代表交易违法或异常；需要结合拨付文件、审批手续和实际用途核对"})
        return min(len(matched_groups), 300)

    def _insert_risk(
        self,
        *,
        project_id: str,
        rule_code: str,
        rule_name: str,
        risk_level: str,
        confidence: float,
        accounts: list[str],
        counterparties: list[str],
        transactions: list[str],
        params: dict,
        detail: dict,
    ) -> None:
        fingerprint = self._fingerprint(rule_code, accounts, counterparties)
        suppression_cache = getattr(self._run_state, "suppression_cache", None)
        if fingerprint in suppression_cache if suppression_cache is not None else self._is_suppressed(project_id, rule_code, accounts, counterparties):
            return
        row = [
            str(uuid4()), project_id, rule_code, rule_name, risk_level, confidence,
            json.dumps(accounts, ensure_ascii=False), json.dumps(counterparties, ensure_ascii=False),
            json.dumps(list(dict.fromkeys(transactions)), ensure_ascii=False),
            json.dumps(params, ensure_ascii=False), json.dumps(detail, ensure_ascii=False),
        ]
        pending = getattr(self._run_state, "pending_risks", None)
        if pending is not None:
            pending.append(row)
            return
        with get_duckdb_connection() as conn:
            conn.execute(
                """
                INSERT INTO risk_clues (
                    id, project_id, rule_code, rule_name, risk_level, confidence,
                    involved_accounts_json, involved_counterparties_json,
                    involved_transactions_json, rule_params_json, calculation_detail_json,
                    review_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                row,
            )

    def _flush_pending_risks(self, project_id: str) -> int:
        rows = getattr(self._run_state, "pending_risks", [])
        # 同一账户的同一种模式只保留一条线索，证据流水和发生次数在线索内汇总。
        merged: dict[tuple[str, str, str], list] = {}
        account_level_rules = {
            "HIGH_FREQUENCY_INTEGER", "PERIODIC_FIXED_AMOUNT",
            "ROBUST_AMOUNT_ANOMALY", "RAPID_ZERO_BALANCE",
        }
        level_rank = {"low": 0, "medium": 1, "high": 2, "critical": 3}
        for row in rows:
            accounts_key = "|".join(sorted(json.loads(row[6] or "[]")))
            counterparties_key = "" if row[2] in account_level_rules else "|".join(sorted(json.loads(row[7] or "[]")))
            key = (row[2], accounts_key, counterparties_key)
            if key not in merged:
                detail = json.loads(row[10] or "{}")
                detail["occurrence_count"] = max(1, int(detail.get("occurrence_count", 1)))
                detail["sample_triggers"] = [detail.get("trigger")] if detail.get("trigger") else []
                row[10] = json.dumps(detail, ensure_ascii=False)
                merged[key] = row
                continue
            target = merged[key]
            transactions = list(dict.fromkeys([*json.loads(target[8] or "[]"), *json.loads(row[8] or "[]")]))[:500]
            target[8] = json.dumps(transactions, ensure_ascii=False)
            merged_counterparties = list(dict.fromkeys([
                *json.loads(target[7] or "[]"), *json.loads(row[7] or "[]")
            ]))[:50]
            target[7] = json.dumps(merged_counterparties, ensure_ascii=False)
            target[5] = max(float(target[5]), float(row[5]))
            if level_rank.get(row[4], 0) > level_rank.get(target[4], 0):
                target[4] = row[4]
            detail = json.loads(target[10] or "{}")
            new_detail = json.loads(row[10] or "{}")
            detail["occurrence_count"] = int(detail.get("occurrence_count", 1)) + max(1, int(new_detail.get("occurrence_count", 1)))
            samples = detail.setdefault("sample_triggers", [])
            if new_detail.get("trigger") and new_detail["trigger"] not in samples and len(samples) < 5:
                samples.append(new_detail["trigger"])
            detail["trigger"] = f"同一账户共出现{detail['occurrence_count']}次相同模式，已合并展示"
            target[10] = json.dumps(detail, ensure_ascii=False)
        compact_rows = list(merged.values())
        review_states = getattr(self._run_state, "review_states", {})
        insert_rows = []
        for row in compact_rows:
            fingerprint = self._review_fingerprint(
                row[2],
                json.loads(row[6] or "[]"),
                json.loads(row[7] or "[]"),
                json.loads(row[8] or "[]"),
            )
            previous = review_states.get(fingerprint)
            if previous:
                row[0] = previous["id"]
            insert_rows.append([
                *row,
                previous["review_status"] if previous else "pending",
                previous["review_conclusion"] if previous else None,
                previous["created_at"] if previous else None,
            ])
        with get_duckdb_connection(transaction=True) as conn:
            conn.execute("DELETE FROM risk_clues WHERE project_id = ?", [project_id])
            if insert_rows:
                conn.executemany(
                    """INSERT INTO risk_clues (
                           id, project_id, rule_code, rule_name, risk_level, confidence,
                           involved_accounts_json, involved_counterparties_json,
                           involved_transactions_json, rule_params_json, calculation_detail_json,
                           review_status, review_conclusion, created_at, updated_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP), CURRENT_TIMESTAMP)""",
                    insert_rows,
                )
        return len(compact_rows)


risk_service = RiskService()
