import json
import re
import unicodedata
from bisect import bisect_left, bisect_right
from collections import defaultdict
from collections import Counter
from datetime import date

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.services.account_identity_service import account_identity_service
from app.services.analysis_scope_service import ANALYSIS_STATUSES, PROFILE_ANALYSIS_STATUSES, analysis_scope_service
from app.services.log_service import write_operation_log




class AnalysisService:
    def person_summaries(self, project_id: str) -> list[dict]:
        return self._entity_summaries(project_id, "person")

    def organization_summaries(self, project_id: str) -> list[dict]:
        """按企业、政府、村集体和事业单位汇总其全部对公账户。"""
        return self._entity_summaries(project_id, "organization")

    def _entity_summaries(self, project_id: str, entity_type: str) -> list[dict]:
        """一次汇总项目内全部人员或单位，避免按主体重复扫描整张流水表。"""
        owner_type = "person" if entity_type == "person" else "company"
        with get_sqlite_connection() as conn:
            if owner_type == "person":
                entities = [dict(row) for row in conn.execute(
                    """SELECT id, person_name AS entity_name, verification_status
                       FROM project_people WHERE project_id = ? ORDER BY person_name""",
                    (project_id,),
                ).fetchall()]
            else:
                entities = [dict(row) for row in conn.execute(
                    """SELECT id, company_name AS entity_name, organization_type, verification_status
                       FROM project_companies WHERE project_id = ? ORDER BY company_name""",
                    (project_id,),
                ).fetchall()]
            account_rows = [dict(row) for row in conn.execute(
                """SELECT owner_entity_id, account_number, card_number, verification_status
                   FROM project_accounts
                   WHERE project_id = ? AND owner_entity_type = ? AND owner_entity_id IS NOT NULL""",
                (project_id, owner_type),
            ).fetchall()]

        entity_by_id = {item["id"]: item for item in entities}
        account_counts: dict[str, int] = defaultdict(int)
        verified_counts: dict[str, int] = defaultdict(int)
        aliases: set[tuple[str, str]] = set()
        for account in account_rows:
            entity_id = account["owner_entity_id"]
            if entity_id not in entity_by_id:
                continue
            account_counts[entity_id] += 1
            if account["verification_status"] == "verified":
                verified_counts[entity_id] += 1
            for value in (account.get("account_number"), account.get("card_number")):
                alias = self._clean_account(value)
                if alias:
                    aliases.add((entity_id, alias))

        metrics: dict[str, dict] = {}
        if aliases:
            with get_duckdb_connection() as conn:
                conn.execute("CREATE TEMP TABLE entity_account_scope(entity_id VARCHAR, account_alias VARCHAR)")
                conn.executemany(
                    "INSERT INTO entity_account_scope VALUES (?, ?)",
                    sorted(aliases),
                )
                rows = conn.execute(
                    """
                    WITH matched AS (
                        SELECT t.transaction_id, m.entity_id, t.transaction_date,
                               t.income_amount, t.expense_amount, t.verification_status,
                               t.internal_transfer_status, t.counterparty_account,
                               t.counterparty_card_number
                        FROM transactions t
                        JOIN entity_account_scope m ON t.account_number = m.account_alias
                        WHERE t.project_id = ? AND t.verification_status IN (?, ?, ?)
                        UNION
                        SELECT t.transaction_id, m.entity_id, t.transaction_date,
                               t.income_amount, t.expense_amount, t.verification_status,
                               t.internal_transfer_status, t.counterparty_account,
                               t.counterparty_card_number
                        FROM transactions t
                        JOIN entity_account_scope m ON t.card_number = m.account_alias
                        WHERE t.project_id = ? AND t.verification_status IN (?, ?, ?)
                    ), classified AS (
                        SELECT matched.*,
                               COALESCE(internal_transfer_status, '') = 'confirmed'
                               OR EXISTS (
                                   SELECT 1 FROM entity_account_scope own
                                   WHERE own.entity_id = matched.entity_id
                                     AND own.account_alias IN (
                                         COALESCE(matched.counterparty_account, ''),
                                         COALESCE(matched.counterparty_card_number, '')
                                     )
                               ) AS is_internal
                        FROM matched
                    )
                    SELECT entity_id, MIN(transaction_date), MAX(transaction_date), COUNT(*),
                           SUM(CASE WHEN verification_status = 'needs_review' THEN 1 ELSE 0 END),
                           SUM(CASE WHEN is_internal THEN COALESCE(income_amount, 0) ELSE 0 END),
                           SUM(CASE WHEN is_internal THEN COALESCE(expense_amount, 0) ELSE 0 END),
                           SUM(CASE WHEN NOT is_internal THEN COALESCE(income_amount, 0) ELSE 0 END),
                           SUM(CASE WHEN NOT is_internal THEN COALESCE(expense_amount, 0) ELSE 0 END)
                    FROM classified GROUP BY entity_id
                    """,
                    [project_id, *PROFILE_ANALYSIS_STATUSES, project_id, *PROFILE_ANALYSIS_STATUSES],
                ).fetchall()
            for row in rows:
                metrics[row[0]] = {
                    "start_date": str(row[1]) if row[1] else None,
                    "end_date": str(row[2]) if row[2] else None,
                    "transaction_count": int(row[3] or 0),
                    "pending_transaction_count": int(row[4] or 0),
                    "internal_income": float(row[5] or 0),
                    "internal_expense": float(row[6] or 0),
                    "external_income": float(row[7] or 0),
                    "external_expense": float(row[8] or 0),
                }

        summaries = []
        for entity in entities:
            entity_id = entity["id"]
            if not account_counts[entity_id]:
                continue
            values = metrics.get(entity_id, {
                "start_date": None, "end_date": None, "transaction_count": 0,
                "pending_transaction_count": 0, "internal_income": 0.0,
                "internal_expense": 0.0, "external_income": 0.0, "external_expense": 0.0,
            })
            summary = {
                "verification_status": entity["verification_status"],
                "account_count": account_counts[entity_id],
                "verified_account_count": verified_counts[entity_id],
                "start_date": values["start_date"], "end_date": values["end_date"],
                "transaction_count": values["transaction_count"],
                "pending_transaction_count": values["pending_transaction_count"],
                "external_income": self._amount(values["external_income"]),
                "external_expense": self._amount(values["external_expense"]),
                "internal_income": self._amount(values["internal_income"]),
                "internal_expense": self._amount(values["internal_expense"]),
                "net_external": self._amount(values["external_income"] - values["external_expense"]),
            }
            if owner_type == "person":
                summary.update({"person_id": entity_id, "person_name": entity["entity_name"]})
            else:
                summary.update({
                    "organization_id": entity_id,
                    "organization_name": entity["entity_name"],
                    "organization_type": entity.get("organization_type") or "company",
                })
            summaries.append(summary)
        return sorted(
            summaries,
            key=lambda item: (float(item["external_income"]) + float(item["external_expense"]), item["account_count"]),
            reverse=True,
        )

    def organization_profile(self, project_id: str, organization_id: str) -> dict:
        with get_sqlite_connection() as conn:
            row = conn.execute(
                """SELECT id, company_name, short_name, credit_code, legal_representative, actual_controller,
                          organization_type, supervising_department, case_role, economic_profile,
                          information_attribute, verification_status, source_type, source_text
                   FROM project_companies WHERE id = ? AND project_id = ?""",
                (organization_id, project_id),
            ).fetchone()
        if not row:
            return {"exists": False}
        organization = dict(row)
        accounts = self._organization_accounts(project_id, organization_id)
        account_numbers = self._account_identifiers(accounts)
        transactions = self._person_transactions(project_id, list(account_numbers))
        owner_names = {self._clean_name(organization.get("company_name")), self._clean_name(organization.get("short_name"))} - {""}
        totals = self._person_totals(transactions, account_numbers, owner_names)
        account_stats, account_stats_by_alias = self._account_stats(accounts)
        categories: dict[str, dict] = defaultdict(lambda: {
            "income": 0.0, "expense": 0.0, "income_count": 0, "expense_count": 0,
            "transaction_ids": [], "bases": Counter(),
        })
        for item in transactions:
            income, expense = float(item["income_amount"] or 0), float(item["expense_amount"] or 0)
            account = account_stats_by_alias.get(self._clean_account(item.get("account_number"))) \
                or account_stats_by_alias.get(self._clean_account(item.get("card_number")))
            if account:
                account["transaction_count"] += 1
                account["income"] += income
                account["expense"] += expense
            internal = item.get("internal_transfer_status") == "confirmed" or self._counterparty_account(item) in account_numbers
            for direction, amount in (("income", income), ("expense", expense)):
                if amount <= 0:
                    continue
                category, basis = self._cashflow_category(item, direction, internal, False)
                categories[category][direction] += amount
                categories[category][f"{direction}_count"] += 1
                categories[category]["transaction_ids"].append(item["transaction_id"])
                categories[category]["bases"][basis] += 1
        risks = self._person_risks(project_id, account_numbers)
        counterparts = self.counterparty_rankings(
            project_id, scope_type="organization", scope_id=organization_id,
            include_unknown=False, include_internal=False,
        )
        start = min((item["transaction_date"] for item in transactions if item["transaction_date"]), default=None)
        end = max((item["transaction_date"] for item in transactions if item["transaction_date"]), default=None)
        type_label = self._organization_type_label(organization.get("organization_type"))
        pending_accounts = sum(1 for item in accounts if item["verification_status"] != "verified")
        conclusion = (
            f"在当前项目已导入且通过校验的流水范围内，{organization['company_name']}作为{type_label}，"
            f"关联{len(accounts)}个对公账户；{start or '未知'}至{end or '未知'}期间对外流入"
            f"{self._amount(totals['external_income'])}元、对外流出{self._amount(totals['external_expense'])}元。"
        )
        if pending_accounts:
            conclusion += f"其中{pending_accounts}个账户归属尚待人工核实。"
        return {
            "exists": True,
            "organization": organization,
            "organization_type_label": type_label,
            "accounts": [
                {**item, "income": self._amount(account_stats[item["account_number"]]["income"]),
                 "expense": self._amount(account_stats[item["account_number"]]["expense"]),
                 "transaction_count": account_stats[item["account_number"]]["transaction_count"]}
                for item in accounts
            ],
            "start_date": str(start) if start else None, "end_date": str(end) if end else None,
            "transaction_count": len(transactions),
            "pending_transaction_count": sum(1 for item in transactions if item.get("verification_status") == "needs_review"),
            "counterparty_count": len(counterparts),
            "total_income": self._amount(totals["total_income"]), "total_expense": self._amount(totals["total_expense"]),
            "external_income": self._amount(totals["external_income"]), "external_expense": self._amount(totals["external_expense"]),
            "internal_income": self._amount(totals["internal_income"]), "internal_expense": self._amount(totals["internal_expense"]),
            "net_external": self._amount(totals["external_income"] - totals["external_expense"]),
            "internal_transfer_count": totals["internal_transfer_count"],
            "counterparties": counterparts[:20], "risks": risks,
            "cashflow_categories": [{
                "category": category, "income": self._amount(data["income"]), "expense": self._amount(data["expense"]),
                "income_count": data["income_count"], "expense_count": data["expense_count"],
                "count": len(set(data["transaction_ids"])),
                "basis": data["bases"].most_common(1)[0][0] if data["bases"] else "待核实",
                "transaction_ids": list(dict.fromkeys(data["transaction_ids"]))[:500],
            } for category, data in sorted(categories.items(), key=lambda value: value[1]["income"] + value[1]["expense"], reverse=True)],
            "conclusion": conclusion,
            "coverage_notice": "单位组织研判按其名下或确认控制的全部对公账户汇总；政府、集体和企业资金必须结合预算、审批、合同及实际用途核对。",
        }

    def person_profile(self, project_id: str, person_id: str) -> dict:
        with get_sqlite_connection() as conn:
            person = conn.execute(
                "SELECT id, person_name, aliases, phone, id_card_no, role_tag, verification_status FROM project_people WHERE id = ? AND project_id = ?",
                (person_id, project_id),
            ).fetchone()
        if not person:
            return {"exists": False}
        person = dict(person)
        accounts = self._person_accounts(project_id, person_id)
        account_numbers = self._account_identifiers(accounts)
        transactions = self._person_transactions(project_id, list(account_numbers))
        person_names = self._person_names(person)
        totals = self._person_totals(transactions, account_numbers, person_names)
        account_stats, account_stats_by_alias = self._account_stats(accounts)
        hours: dict[str, dict] = defaultdict(lambda: {"count": 0, "amount": 0.0})
        categories: dict[str, dict] = defaultdict(lambda: {
            "income": 0.0, "expense": 0.0, "income_count": 0, "expense_count": 0,
            "transaction_ids": [], "bases": Counter(),
        })
        behavior_transaction_ids: dict[str, list[str]] = defaultdict(list)
        for item in transactions:
            income, expense = float(item["income_amount"] or 0), float(item["expense_amount"] or 0)
            account = account_stats_by_alias.get(self._clean_account(item.get("account_number"))) \
                or account_stats_by_alias.get(self._clean_account(item.get("card_number")))
            if account:
                account["transaction_count"] += 1; account["income"] += income; account["expense"] += expense
            hour = str(item["transaction_time"] or "未知")[:2] or "未知"
            hours[hour]["count"] += 1; hours[hour]["amount"] += income + expense
            internal = item.get("internal_transfer_status") == "confirmed" or self._counterparty_account(item) in account_numbers
            possible_internal = not internal and self._clean_name(item.get("counterparty_name")) in person_names
            if internal:
                behavior_transaction_ids["internal_transfer"].append(item["transaction_id"])
            if possible_internal:
                behavior_transaction_ids["possible_internal_transfer"].append(item["transaction_id"])
            behavior_transaction_ids[f"hour:{hour}"].append(item["transaction_id"])
            if income > 0:
                category, basis = self._cashflow_category(item, "income", internal, possible_internal)
                categories[category]["income"] += income
                categories[category]["income_count"] += 1
                categories[category]["transaction_ids"].append(item["transaction_id"])
                categories[category]["bases"][basis] += 1
            if expense > 0:
                category, basis = self._cashflow_category(item, "expense", internal, possible_internal)
                categories[category]["expense"] += expense
                categories[category]["expense_count"] += 1
                categories[category]["transaction_ids"].append(item["transaction_id"])
                categories[category]["bases"][basis] += 1

        risks = self._person_risks(project_id, account_numbers)
        roles = []
        risk_codes = {item["rule_code"] for item in risks}
        if "QUICK_IN_OUT" in risk_codes:
            roles.append({"label": "疑似中转角色", "confidence": 0.86, "basis": "关联账户命中快进快出规则", "type": "system"})
        if "SCATTER_IN_CONCENTRATED_OUT" in risk_codes:
            roles.append({"label": "疑似归集/分散角色", "confidence": 0.82, "basis": "关联账户命中分散转入、集中转出规则", "type": "system"})
        if not roles:
            roles.append({"label": "待人工研判", "confidence": 0.0, "basis": "尚无足够规则依据", "type": "system"})
        start = min((item["transaction_date"] for item in transactions if item["transaction_date"]), default=None)
        end = max((item["transaction_date"] for item in transactions if item["transaction_date"]), default=None)
        pending_accounts = sum(1 for item in accounts if item["verification_status"] != "verified")
        conclusion = (
            f"在当前项目已导入且已通过校验的流水范围内，{person['person_name']}关联{len(accounts)}个账户，"
            f"在{start or '未知'}至{end or '未知'}期间对外流入{self._amount(totals['external_income'])}元、"
            f"对外流出{self._amount(totals['external_expense'])}元。"
        )
        if totals["internal_income"] or totals["internal_expense"]:
            conclusion += f"系统识别到账户体系内部划转收入{self._amount(totals['internal_income'])}元、支出{self._amount(totals['internal_expense'])}元，已从对外收支统计中剔除。"
        if totals["possible_internal_transfer_count"]:
            conclusion += f"另有{totals['possible_internal_transfer_count']}笔记录仅出现账户所有人同名但缺少可核对账号，系统未自动剔除，需人工确认。"
        if pending_accounts:
            conclusion += f"其中{pending_accounts}个账户归属尚待人工确认。"
        ranked_counterparts = self.counterparty_rankings(
            project_id, scope_type="person", scope_id=person_id,
            include_unknown=False, include_internal=False,
        )
        return {
            "exists": True, "person": person, "accounts": [
                {**item, "income": self._amount(account_stats[item["account_number"]]["income"]), "expense": self._amount(account_stats[item["account_number"]]["expense"]), "transaction_count": account_stats[item["account_number"]]["transaction_count"]}
                for item in accounts
            ],
            "start_date": str(start) if start else None, "end_date": str(end) if end else None,
            "transaction_count": len(transactions),
            "pending_transaction_count": sum(1 for item in transactions if item.get("verification_status") == "needs_review"),
            "counterparty_count": len(ranked_counterparts),
            "total_income": self._amount(totals["total_income"]), "total_expense": self._amount(totals["total_expense"]),
            "external_income": self._amount(totals["external_income"]), "external_expense": self._amount(totals["external_expense"]),
            "net_external": self._amount(totals["external_income"] - totals["external_expense"]),
            "internal_income": self._amount(totals["internal_income"]), "internal_expense": self._amount(totals["internal_expense"]),
            "internal_transfer_count": totals["internal_transfer_count"],
            "possible_internal_transfer_count": totals["possible_internal_transfer_count"],
            "counterparties": ranked_counterparts[:20],
            "hour_distribution": [{"hour": hour, "count": data["count"], "amount": self._amount(data["amount"])} for hour, data in sorted(hours.items())],
            "behavior_transaction_ids": {
                key: list(dict.fromkeys(ids))[:500]
                for key, ids in behavior_transaction_ids.items()
            },
            "cashflow_categories": [
                {
                    "category": category,
                    "income": self._amount(data["income"]), "expense": self._amount(data["expense"]),
                    "income_count": data["income_count"], "expense_count": data["expense_count"],
                    "count": len(set(data["transaction_ids"])),
                    "basis": data["bases"].most_common(1)[0][0] if data["bases"] else "待核实",
                    "transaction_ids": list(dict.fromkeys(data["transaction_ids"]))[:500],
                    "detail_truncated": len(set(data["transaction_ids"])) > 500,
                }
                for category, data in sorted(categories.items(), key=lambda row: row[1]["income"] + row[1]["expense"], reverse=True)
            ],
            "risks": risks, "roles": roles, "conclusion": conclusion,
            "coverage_notice": "仅覆盖当前项目已导入的账户和已通过校验或人工复核的流水。账户归属为待确认状态时，应先核实后再形成案件结论。",
        }

    @staticmethod
    def _backfill_statement_ownerships(project_id: str) -> None:
        """兼容功能上线前已解析的流水，首次进入人员视图时补齐归属关系。"""
        with get_duckdb_connection() as conn:
            file_ids = [row[0] for row in conn.execute(
                "SELECT DISTINCT source_file_id FROM transactions WHERE project_id = ?", [project_id]
            ).fetchall()]
        if not file_ids:
            return
        from app.services.entity_service import entity_service
        for source_file_id in file_ids:
            entity_service.reconcile_statement_accounts(project_id, source_file_id)

    @staticmethod
    def _amount(value: float) -> str:
        return f"{value:.2f}"

    @classmethod
    def _account_identifiers(cls, accounts: list[dict]) -> set[str]:
        return {
            number
            for account in accounts
            for value in (account.get("account_number"), account.get("card_number"))
            if (number := cls._clean_account(value))
        }

    @classmethod
    def _account_stats(cls, accounts: list[dict]) -> tuple[dict[str, dict], dict[str, dict]]:
        canonical: dict[str, dict] = {}
        aliases: dict[str, dict] = {}
        for account in accounts:
            key = account["account_number"]
            stats = {**account, "transaction_count": 0, "income": 0.0, "expense": 0.0}
            canonical[key] = stats
            for value in (account.get("account_number"), account.get("card_number")):
                normalized = cls._clean_account(value)
                if normalized:
                    aliases[normalized] = stats
        return canonical, aliases

    @classmethod
    def _counterparty_account(cls, transaction: dict) -> str:
        return cls._clean_account(
            transaction.get("counterparty_account") or transaction.get("counterparty_card_number")
        )

    def _person_accounts(self, project_id: str, person_id: str) -> list[dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """SELECT id, account_name, account_number, card_number, bank_name, account_type,
                          account_type_confidence, account_type_basis, verification_status
                   FROM project_accounts WHERE project_id = ? AND owner_entity_type = 'person' AND owner_entity_id = ?
                   ORDER BY account_number""",
                (project_id, person_id),
            ).fetchall()
        result = []
        for row in rows:
            if not row["account_number"]:
                continue
            item = dict(row)
            inferred = account_identity_service.infer_account_type(item.get("card_number") or item["account_number"], item.get("account_name"))
            if item.get("card_number") and item["card_number"] != item["account_number"]:
                inferred = {"code": "bank_account", "label": "银行账号（关联卡号）", "confidence": 0.94, "basis": "原始材料同时提供了银行账号和独立银行卡号"}
            if item.get("account_type"):
                inferred["code"] = item["account_type"]
            item.update({"account_type": inferred["code"], "account_type_label": "银行账号（关联卡号）" if item.get("card_number") and item["card_number"] != item["account_number"] else self._account_type_label(inferred["code"]), "account_type_confidence": item.get("account_type_confidence") or inferred["confidence"], "account_type_basis": item.get("account_type_basis") or inferred["basis"]})
            result.append(item)
        return result

    def _organization_accounts(self, project_id: str, organization_id: str) -> list[dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """SELECT id, account_name, account_number, card_number, bank_name, account_type,
                          account_type_confidence, account_type_basis, verification_status
                   FROM project_accounts
                   WHERE project_id = ? AND owner_entity_type = 'company' AND owner_entity_id = ?
                   ORDER BY account_number""",
                (project_id, organization_id),
            ).fetchall()
        result = []
        for row in rows:
            if not row["account_number"]:
                continue
            item = dict(row)
            inferred = account_identity_service.infer_account_type(item.get("card_number") or item["account_number"], item.get("account_name"))
            item.update({
                "account_type": item.get("account_type") or inferred["code"],
                "account_type_label": self._account_type_label(item.get("account_type") or inferred["code"]),
                "account_type_confidence": item.get("account_type_confidence") or inferred["confidence"],
                "account_type_basis": item.get("account_type_basis") or inferred["basis"],
            })
            result.append(item)
        return result

    @staticmethod
    def _organization_type_label(value: str | None) -> str:
        return {
            "government": "政府或财政单位", "collective": "村集体或基层组织",
            "institution": "事业单位", "social_organization": "社会组织", "company": "企业",
        }.get(value or "company", "其他单位组织")

    def _person_transactions(self, project_id: str, account_numbers: list[str]) -> list[dict]:
        if not account_numbers:
            return []
        account_condition, account_params = analysis_scope_service.account_condition(account_numbers)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT transaction_id, source_file_id, source_page, source_row,
                           account_number, card_number, account_name, bank_name, transaction_date, transaction_time,
                           income_amount, expense_amount, balance, counterparty_name, counterparty_account,
                           counterparty_card_number,
                           counterparty_bank, transaction_summary, transaction_category, channel_category,
                           direct_source_type, direct_source_subtype, fund_nature, source_manual_type,
                           direct_destination_type, direct_destination_subtype, fund_use_nature,
                           verification_status, internal_transfer_status
                    FROM transactions WHERE project_id = ? AND verification_status IN (?, ?, ?)
                    AND {account_condition} ORDER BY transaction_date, transaction_time, source_row""",
                [project_id, *PROFILE_ANALYSIS_STATUSES, *account_params],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    @classmethod
    def _person_totals(cls, transactions: list[dict], account_numbers: set[str], owner_names: set[str] | None = None) -> dict:
        normalized_accounts = {cls._clean_account(item) for item in account_numbers if cls._clean_account(item)}
        owner_names = owner_names or set()
        totals = {"total_income": 0.0, "total_expense": 0.0, "external_income": 0.0, "external_expense": 0.0, "internal_income": 0.0, "internal_expense": 0.0, "internal_transfer_count": 0, "possible_internal_transfer_count": 0}
        for item in transactions:
            income, expense = float(item["income_amount"] or 0), float(item["expense_amount"] or 0)
            totals["total_income"] += income; totals["total_expense"] += expense
            counterparty_account = cls._counterparty_account(item)
            internal = item.get("internal_transfer_status") == "confirmed" or bool(counterparty_account and counterparty_account in normalized_accounts)
            possible_internal = not internal and cls._clean_name(item.get("counterparty_name")) in owner_names
            if internal:
                totals["internal_income"] += income; totals["internal_expense"] += expense
                totals["internal_transfer_count"] += 1
            else:
                totals["external_income"] += income; totals["external_expense"] += expense
                if possible_internal:
                    totals["possible_internal_transfer_count"] += 1
        return totals

    def confirm_internal_transfers(self, project_id: str, person_id: str, transaction_ids: list[str]) -> dict:
        """人工确认同名账户交易为本人账户内部划转。"""
        transaction_ids = list(dict.fromkeys(item for item in transaction_ids if item))[:500]
        if not transaction_ids:
            return {"updated_count": 0}
        accounts = self._person_accounts(project_id, person_id)
        account_numbers = sorted(self._account_identifiers(accounts))
        if not account_numbers:
            return {"updated_count": 0}
        transaction_placeholders = ",".join("?" for _ in transaction_ids)
        account_condition, account_params = analysis_scope_service.account_condition(account_numbers)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""SELECT transaction_id FROM transactions
                    WHERE project_id = ?
                      AND transaction_id IN ({transaction_placeholders})
                      AND {account_condition}
                      AND COALESCE(internal_transfer_status, '') <> 'confirmed'""",
                [project_id, *transaction_ids, *account_params],
            ).fetchall()
            allowed_ids = [row[0] for row in rows]
            if allowed_ids:
                allowed_placeholders = ",".join("?" for _ in allowed_ids)
                conn.execute(
                    f"""UPDATE transactions
                        SET internal_transfer_status = 'confirmed',
                            internal_transfer_reason = '办案人员在人员资金画像中确认属于本人账户内部划转',
                            internal_transfer_confidence = 1.0,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE project_id = ? AND transaction_id IN ({allowed_placeholders})""",
                    [project_id, *allowed_ids],
                )
        if allowed_ids:
            write_operation_log(
                project_id=project_id,
                user_id=None,
                action_type="confirm_internal_transfers",
                target_type="transaction",
                target_id=person_id,
                detail={"transaction_ids": allowed_ids, "updated_count": len(allowed_ids)},
            )
            from app.services.analysis_refresh_service import analysis_refresh_service
            analysis_refresh_service.mark_changed(project_id, f"确认本人账户内部划转：{person_id}")
        return {"updated_count": len(allowed_ids)}

    @classmethod
    def _person_names(cls, person: dict) -> set[str]:
        names = {cls._clean_name(person.get("person_name"))}
        try:
            names.update(cls._clean_name(item) for item in json.loads(person.get("aliases") or "[]") if item)
        except (TypeError, json.JSONDecodeError):
            pass
        return {name for name in names if name}

    @classmethod
    def _cashflow_category(cls, item: dict, direction: str, internal: bool = False, possible_internal: bool = False) -> tuple[str, str]:
        """按收支方向分别分类；明确字段优先，摘要只作为辅助依据。"""
        if internal:
            return "本人账户内部划转", "对方账号属于该人员账户体系"
        if possible_internal:
            return "疑似本人账户划转（待确认）", "交易对手姓名与账户所有人相同，但缺少可核对的完整对方账号"

        if direction == "income":
            manual = cls._clean_name(item.get("source_manual_type"))
            explicit = " ".join(str(item.get(key) or "") for key in (
                "direct_source_type", "direct_source_subtype", "fund_nature", "transaction_category",
            ))
        else:
            manual = ""
            explicit = " ".join(str(item.get(key) or "") for key in (
                "direct_destination_type", "direct_destination_subtype", "fund_use_nature", "transaction_category",
            ))
        summary = str(item.get("transaction_summary") or "")
        counterparty = str(item.get("counterparty_name") or "")
        text = f"{manual} {explicit} {summary} {counterparty}"
        basis = "人工确认" if manual else "结构化资金字段" if explicit.strip() else "交易摘要关键词"

        if direction == "income":
            rules = (
                ("工资、奖金与津补贴", ("工资", "薪酬", "奖金", "绩效", "津贴", "代发")),
                ("劳务、咨询与佣金", ("劳务", "咨询费", "顾问费", "讲课费", "评审费", "佣金")),
                ("报销与单位返还", ("报销", "差旅", "备用金归还", "垫付款", "费用退回")),
                ("经营、货款与工程款", ("经营收入", "货款", "工程款", "项目款", "销售", "服务费", "租金", "承包", "商户结算", "收单结算", "POS结算")),
                ("借款与贷款资金", ("借款", "贷款", "放款", "融资", "借呗", "微粒贷", "消费贷")),
                ("理财赎回与投资收益", ("赎回", "理财到期", "投资收益", "基金分红", "证券转入", "银证转账", "利息")),
                ("退款、退税与返还", ("退款", "退货", "原路退回", "退税", "押金返还", "保证金退回", "转账退回")),
                ("保险、赔偿与补偿", ("保险赔付", "理赔", "赔偿", "补偿款", "拆迁补偿", "征地补偿")),
                ("政府补助与社会保障", ("财政拨款", "政府补助", "专项资金", "涉农补贴", "养老金", "社保", "医保", "公积金", "救助")),
                ("现金存入", ("现金存入", "存现", "现金存款", "ATM存款", "柜面存款")),
                ("第三方支付提现与结算", ("微信提现", "微信零钱提现", "支付宝提现", "支付平台提现", "商家收款提现", "电商平台结算")),
                ("第三方支付转入（性质待核实）", ("财付通", "支付宝", "合众易宝", "拼多多支付", "京东支付", "抖音支付")),
                ("信用卡还款入账", ("ATM/CDM还款", "信用卡还款入账", "还款存入")),
                ("家庭及亲友往来", ("家庭往来", "亲属转入", "配偶转入", "生活费", "赠与", "礼金", "红包")),
                ("企业或组织转入", ("企业或组织转入", "公司往来", "股东往来", "关联企业转入", "单位支付")),
            )
            fallback = "其他转账收入（性质待核实）" if cls._clean_name(counterparty) or any(word in summary for word in ("转入", "来帐", "来账", "转账", "转帐", "存入")) else "未分类收入"
        else:
            rules = (
                ("日常消费与生活缴费", ("消费", "购物", "餐饮", "超市", "生活缴费", "水费", "电费", "燃气", "话费", "网购")),
                ("现金取款", ("取现", "取款", "现金支取", "ATM取款", "柜面取款")),
                ("贷款、信用卡与债务偿还", ("还款", "信用卡", "贷款扣款", "偿还借款", "本息")),
                ("经营采购与费用支出", ("采购", "货款", "工程款", "服务费", "经营支出", "工资发放", "办公费", "差旅费")),
                ("理财、证券与保险支出", ("购买理财", "基金申购", "证券转出", "银证转账", "保险费", "保费", "投资")),
                ("房产、车辆与大额资产", ("购房", "房款", "装修", "购车", "车辆", "房贷", "车贷")),
                ("教育、医疗与公共服务", ("学费", "教育", "培训", "医疗", "医院", "药费", "社保缴费")),
                ("税费、财政与行政缴款", ("税款", "缴税", "TAX", "财政缴款", "罚款", "行政收费", "法院执行")),
                ("银行手续费、利息与账户费用", ("手续费", "管理费", "账户管理费", "利息交易", "转出费用", "年费")),
                ("自动扣款（用途待核实）", ("扣款", "代扣")),
                ("第三方支付与平台消费", ("财付通", "微信支付", "支付宝", "银联", "网联", "快捷支付", "合众支付", "合众易宝", "抖音支付", "京东支付", "网银在线", "拼多多支付")),
                ("家庭及亲友转出", ("家庭往来", "亲属转出", "配偶转出", "生活费", "赠与", "礼金", "红包")),
                ("退款与资金退回", ("退款支出", "退还", "原路退回", "保证金退还")),
            )
            fallback = "其他转账支出（用途待核实）" if cls._clean_name(counterparty) else "未分类支出"

        for category, keywords in rules:
            if any(keyword in text for keyword in keywords):
                return category, basis
        return fallback, "仅识别到交易方向和交易对象，经济性质待核实"

    def _person_risks(self, project_id: str, account_numbers: set[str]) -> list[dict]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """SELECT rule_code, rule_name, risk_level, confidence, calculation_detail_json,
                           involved_accounts_json, involved_transactions_json
                    FROM risk_clues WHERE project_id = ? ORDER BY created_at DESC""",
                [project_id],
            ).fetchall()
        result = []
        for code, name, level, confidence, detail, accounts, transactions in rows:
            try: involved_accounts = set(json.loads(accounts or "[]"))
            except (TypeError, json.JSONDecodeError): involved_accounts = set()
            if account_numbers.intersection(involved_accounts):
                try: detail_data = json.loads(detail or "{}")
                except (TypeError, json.JSONDecodeError): detail_data = {"说明": str(detail or "")}
                try: transaction_ids = json.loads(transactions or "[]")
                except (TypeError, json.JSONDecodeError): transaction_ids = []
                result.append({
                    "rule_code": code, "rule_name": name, "risk_level": level, "confidence": confidence,
                    "detail": detail_data, "explanation": detail_data.get("trigger") or "该规则在关联账户流水中达到设定条件，需结合原始凭证核对交易背景。",
                    "transaction_ids": transaction_ids,
                })
        return result[:20]
    def account_profile(self, project_id: str, account_number: str) -> dict:
        """Build a traceable profile from transactions already accepted for analysis."""
        is_unknown = account_number == "未识别账户"
        if is_unknown:
            account_condition = "COALESCE(NULLIF(account_number, ''), '未识别账户') = ?"
            account_params = [account_number]
            risk_accounts = {account_number}
        else:
            account_scope = analysis_scope_service.resolve(project_id, "account", account_number)
            account_condition, account_params = analysis_scope_service.account_condition(account_scope.accounts)
            risk_accounts = set(account_scope.accounts)
        with get_duckdb_connection() as conn:
            summary_row = conn.execute(
                f"""
                SELECT COALESCE(MAX(account_name), ''), COALESCE(MAX(bank_name), ''),
                       MIN(transaction_date), MAX(transaction_date), COUNT(*),
                       COUNT(*) FILTER (WHERE COALESCE(income_amount, 0) > 0),
                       COUNT(*) FILTER (WHERE COALESCE(expense_amount, 0) > 0),
                       COUNT(DISTINCT transaction_date), COUNT(DISTINCT NULLIF(counterparty_name, '')),
                       SUM(COALESCE(income_amount, 0)), SUM(COALESCE(expense_amount, 0)),
                       MAX(COALESCE(income_amount, 0)), MAX(COALESCE(expense_amount, 0)),
                       AVG(balance), MIN(balance), MAX(balance),
                       COUNT(*) FILTER (WHERE TRY_CAST(SUBSTR(transaction_time, 1, 2) AS INTEGER) BETWEEN 0 AND 5),
                       COUNT(*) FILTER (WHERE GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) >= 10000
                           AND GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0)) = FLOOR(GREATEST(COALESCE(income_amount, 0), COALESCE(expense_amount, 0))))
                FROM transactions
                WHERE project_id = ? AND verification_status IN (?, ?) AND {account_condition}
                """, [project_id, *ANALYSIS_STATUSES, *account_params]
            ).fetchone()
            latest = conn.execute(
                f"""SELECT balance, transaction_date FROM transactions
                WHERE project_id = ? AND verification_status IN (?, ?) AND {account_condition}
                ORDER BY transaction_date DESC NULLS LAST, transaction_time DESC NULLS LAST, source_row DESC LIMIT 1""",
                [project_id, *ANALYSIS_STATUSES, *account_params],
            ).fetchone()
            counterparty_rows = conn.execute(
                f"""SELECT COALESCE(NULLIF(counterparty_name, ''), '未识别交易对手') AS name,
                    COALESCE(NULLIF(counterparty_account, ''), counterparty_card_number, '') AS account, COUNT(*) AS count,
                    SUM(COALESCE(income_amount, 0)) AS income, SUM(COALESCE(expense_amount, 0)) AS expense,
                    MAX(transaction_date) AS last_date,
                    COUNT(*) FILTER (WHERE TRY_CAST(SUBSTR(transaction_time, 1, 2) AS INTEGER) BETWEEN 0 AND 5) AS night_count
                FROM transactions WHERE project_id = ? AND verification_status IN (?, ?) AND {account_condition}
                GROUP BY 1, 2""",
                [project_id, *ANALYSIS_STATUSES, *account_params],
            ).fetchall()
            profile_transactions = conn.execute(
                f"""SELECT transaction_date, COALESCE(NULLIF(counterparty_name, ''), '未识别交易对手'),
                    COALESCE(NULLIF(counterparty_account, ''), counterparty_card_number, ''), COALESCE(income_amount, 0), COALESCE(expense_amount, 0)
                FROM transactions WHERE project_id = ? AND verification_status IN (?, ?) AND {account_condition}
                ORDER BY transaction_date, transaction_time, source_row""",
                [project_id, *ANALYSIS_STATUSES, *account_params],
            ).fetchall()
            hours = conn.execute(
                f"""SELECT COALESCE(SUBSTR(transaction_time, 1, 2), '未知') AS hour, COUNT(*) AS count,
                    SUM(COALESCE(income_amount, 0) + COALESCE(expense_amount, 0)) AS amount
                FROM transactions WHERE project_id = ? AND verification_status IN (?, ?) AND {account_condition}
                GROUP BY 1 ORDER BY 1""", [project_id, *ANALYSIS_STATUSES, *account_params]
            ).fetchall()
            balance_trend = conn.execute(
                f"""SELECT transaction_date, MAX(balance) AS balance FROM transactions
                WHERE project_id = ? AND verification_status IN (?, ?) AND {account_condition} AND transaction_date IS NOT NULL
                GROUP BY transaction_date ORDER BY transaction_date""", [project_id, *ANALYSIS_STATUSES, *account_params]
            ).fetchall()
            categories = conn.execute(
                f"""SELECT CASE
                    WHEN transaction_summary ILIKE '%工资%' THEN '工资/劳务'
                    WHEN transaction_summary ILIKE '%现金%' OR transaction_summary ILIKE '%取现%' OR transaction_summary ILIKE '%存现%' THEN '现金存取'
                    WHEN transaction_summary ILIKE '%贷款%' OR transaction_summary ILIKE '%还款%' THEN '借贷/还款'
                    WHEN transaction_summary ILIKE '%理财%' OR transaction_summary ILIKE '%基金%' OR transaction_summary ILIKE '%证券%' THEN '理财投资'
                    WHEN transaction_summary ILIKE '%货款%' OR transaction_summary ILIKE '%工程%' OR transaction_summary ILIKE '%采购%' THEN '经营往来'
                    ELSE '其他/未分类' END AS category,
                    SUM(COALESCE(income_amount,0)) AS income, SUM(COALESCE(expense_amount,0)) AS expense, COUNT(*) AS count
                FROM transactions WHERE project_id = ? AND verification_status IN (?, ?) AND {account_condition}
                GROUP BY 1 ORDER BY (SUM(COALESCE(income_amount,0))+SUM(COALESCE(expense_amount,0))) DESC""", [project_id, *ANALYSIS_STATUSES, *account_params]
            ).fetchall()
            risk_rows = conn.execute(
                """SELECT rule_code, rule_name, risk_level, confidence, calculation_detail_json,
                          involved_counterparties_json, involved_accounts_json
                   FROM risk_clues WHERE project_id = ? ORDER BY created_at DESC""",
                [project_id],
            ).fetchall()
            risks = []
            for row in risk_rows:
                try:
                    involved_accounts = {
                        account_identity_service.normalize_number(value)
                        for value in json.loads(row[6] or "[]")
                    }
                except (TypeError, json.JSONDecodeError):
                    involved_accounts = set()
                if risk_accounts.intersection(involved_accounts):
                    risks.append(row[:6])
                if len(risks) >= 20:
                    break
        if not summary_row or summary_row[4] == 0:
            return {"account_number": account_number, "exists": False}
        (name, bank, start, end, count, income_count, expense_count, active_days, cp_count, income, expense, max_income, max_expense, avg_balance, min_balance, max_balance, night_count, integer_count) = summary_row
        def amount(value): return str(value or 0)
        total_amount = float(income or 0) + float(expense or 0)
        residence_hours = self._estimated_residence_hours(profile_transactions)
        roles = []
        risk_codes = {risk[0] for risk in risks}
        if "QUICK_IN_OUT" in risk_codes: roles.append({"label": "疑似中转账户", "confidence": 0.86, "basis": "命中快进快出规则", "type": "system"})
        if "SCATTER_IN_CONCENTRATED_OUT" in risk_codes: roles.append({"label": "疑似归集/分散账户", "confidence": 0.82, "basis": "命中分散转入、集中转出规则", "type": "system"})
        if not roles: roles.append({"label": "待人工研判", "confidence": 0.0, "basis": "尚无足够规则依据", "type": "system"})
        conclusion = f"在当前项目已导入且已通过校验的流水范围内，该账户在{start or '未知'}至{end or '未知'}期间共发生{count}笔交易，累计流入{amount(income)}元、流出{amount(expense)}元。"
        if risks: conclusion += f"系统识别到{len(risks)}条关联风险线索，需结合原始流水及交易背景人工核实。"
        return {
            "exists": True, "account_number": account_number, "account_name": name, "bank_name": bank,
            "start_date": str(start) if start else None, "end_date": str(end) if end else None,
            "transaction_count": count, "income_count": income_count, "expense_count": expense_count,
            "active_days": active_days, "counterparty_count": cp_count, "total_income": amount(income), "total_expense": amount(expense),
            "net_income": amount((income or 0) - (expense or 0)), "max_income": amount(max_income), "max_expense": amount(max_expense),
            "average_balance": amount(avg_balance), "min_balance": amount(min_balance), "max_balance": amount(max_balance),
            "latest_balance": amount(latest[0]) if latest else None, "latest_balance_date": str(latest[1]) if latest and latest[1] else None,
            "night_transaction_count": night_count, "night_ratio": round(night_count / count, 4) if count else 0,
            "integer_transaction_count": integer_count, "integer_ratio": round(integer_count / count, 4) if count else 0,
            "estimated_residence_hours": residence_hours,
            "balance_trend": [{"date": str(row[0]), "balance": amount(row[1])} for row in balance_trend],
            "cashflow_categories": [{"category": row[0], "income": amount(row[1]), "expense": amount(row[2]), "count": row[3]} for row in categories],
            "counterparties": self._score_counterparties(counterparty_rows, profile_transactions, end, risks, self._counterparty_tags(project_id), name),
            "hour_distribution": [{"hour": row[0], "count": row[1], "amount": amount(row[2])} for row in hours],
            "risks": [{"rule_code": row[0], "rule_name": row[1], "risk_level": row[2], "confidence": row[3], "detail": row[4]} for row in risks],
            "roles": roles, "conclusion": conclusion, "coverage_notice": "仅覆盖当前项目中已导入并通过校验的账户与流水，未导入账户属于分析盲区。"
        }

    def _estimated_residence_hours(self, transactions: list) -> float | None:
        """Approximation from each incoming transaction to the next later outgoing transaction."""
        waits = []
        next_expense_date = None
        # transactions 已按时间排序。倒序扫描即可记住每笔入账后的最近支出，
        # 避免原先逐笔向后查找造成二次方级别的比较。
        for transaction_date, _, _, income, expense in reversed(transactions):
            if transaction_date and float(income or 0) > 0 and next_expense_date:
                waits.append(max(0, (next_expense_date - transaction_date).days * 24))
            if transaction_date and float(expense or 0) > 0:
                next_expense_date = transaction_date
        return round(sum(waits) / len(waits), 1) if waits else None

    def _counterparty_tags(self, project_id: str) -> dict[str, list[dict]]:
        with get_sqlite_connection() as conn:
            rows = conn.execute("SELECT * FROM manual_tags WHERE project_id = ? AND target_type = 'counterparty'", (project_id,)).fetchall()
        output: dict[str, list[dict]] = {}
        for row in rows: output.setdefault(row["target_key"], []).append(dict(row))
        return output

    def _score_counterparties(self, rows: list, transactions: list, end_date, risks: list, manual_tags: dict[str, list[dict]], owner_name: str = "") -> list[dict]:
        """Score counterparties with transparent, bounded rule components (0-100)."""
        max_amount = max((float(row[3] or 0) + float(row[4] or 0) for row in rows), default=1)
        max_count = max((int(row[2] or 0) for row in rows), default=1)
        outgoing_by_day: Counter[int] = Counter()
        incoming_by_counterparty: dict[tuple[object, object], list[tuple[int, float]]] = defaultdict(list)
        for tx_date, tx_name, tx_account, tx_income, tx_expense in transactions:
            day = self._day_number(tx_date)
            if day is None:
                continue
            expense = float(tx_expense or 0)
            income = float(tx_income or 0)
            if expense > 0:
                outgoing_by_day[day] += expense
            if income > 0:
                incoming_by_counterparty[(tx_name, tx_account)].append((day, income))

        outgoing_days = sorted(outgoing_by_day)
        outgoing_prefix = [0.0]
        for day in outgoing_days:
            outgoing_prefix.append(outgoing_prefix[-1] + outgoing_by_day[day])

        def outgoing_amount(start_day: int, window_days: int = 3) -> float:
            left = bisect_left(outgoing_days, start_day)
            right = bisect_right(outgoing_days, start_day + window_days)
            return outgoing_prefix[right] - outgoing_prefix[left]

        risk_entities = []
        for risk in risks:
            try:
                risk_entities.append(set(json.loads(risk[5] or "[]")))
            except (TypeError, json.JSONDecodeError):
                risk_entities.append(set())
        result = []
        for row in rows:
            name, account, count, in_amount, out_amount, last_date, night_count = row
            display_name, object_type, _ = self._counterparty_identity(name, None)
            if object_type in {"unknown", "platform", "channel"} or (owner_name and self._clean_name(display_name) == self._clean_name(owner_name)):
                continue
            amount_value = float(in_amount or 0) + float(out_amount or 0)
            quick_count = sum(
                1
                for tx_day, tx_income in incoming_by_counterparty.get((name, account), [])
                if outgoing_amount(tx_day) >= tx_income * 0.8
            )
            risk_hits = sum(
                1 for involved in risk_entities
                if name in involved or (account and account in involved)
            )
            recency = 0
            if end_date and last_date:
                days_ago = (end_date - last_date).days
                recency = 10 if days_ago <= 30 else 6 if days_ago <= 90 else 2
            tags = manual_tags.get(f"{name}|{account}", [])
            manual_score = 10 if any(item["tag_name"] in {"重点", "高风险", "重点核查"} for item in tags) else -10 if any(item["tag_name"] == "排除" for item in tags) else 0
            components = {
                "资金规模": round(35 * amount_value / max_amount, 1),
                "交易频率": round(20 * int(count) / max_count, 1),
                "最近活跃": recency,
                "夜间交易": round(10 * min(1, int(night_count or 0) / max(int(count), 1) / 0.2), 1),
                "快进快出关联": 15 if quick_count else 0,
                "风险规则命中": 10 if risk_hits else 0,
                "人工标签": manual_score,
            }
            result.append({"name": display_name, "account": account, "count": count, "income": str(in_amount or 0), "expense": str(out_amount or 0),
                           "last_date": str(last_date) if last_date else None, "night_count": night_count, "quick_in_out_count": quick_count,
                           "risk_hit_count": risk_hits, "manual_tags": tags, "focus_score": max(0, round(sum(components.values()), 1)), "score_components": components})
        return sorted(result, key=lambda item: (item["focus_score"], float(item["income"]) + float(item["expense"])), reverse=True)[:20]

    @staticmethod
    def _day_number(value) -> int | None:
        if value is None:
            return None
        if hasattr(value, "toordinal"):
            return value.toordinal()
        try:
            return date.fromisoformat(str(value)[:10]).toordinal()
        except ValueError:
            return None

    def account_summaries(self, project_id: str) -> list[dict]:
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    COALESCE(NULLIF(account_number, ''), '未识别账户') AS account_number,
                    COALESCE(MAX(account_name), '') AS account_name,
                    COALESCE(MAX(bank_name), '') AS bank_name,
                    MIN(transaction_date) AS start_date,
                    MAX(transaction_date) AS end_date,
                    SUM(COALESCE(income_amount, 0)) AS total_income,
                    SUM(COALESCE(expense_amount, 0)) AS total_expense,
                    SUM(COALESCE(income_amount, 0) - COALESCE(expense_amount, 0)) AS net_income,
                    COUNT(*) AS transaction_count,
                    COUNT(DISTINCT transaction_date) AS active_days,
                    MAX(COALESCE(income_amount, 0)) AS max_income,
                    MAX(COALESCE(expense_amount, 0)) AS max_expense
                FROM transactions
                WHERE project_id = ?
                  AND verification_status IN (?, ?)
                GROUP BY COALESCE(NULLIF(account_number, ''), '未识别账户')
                ORDER BY transaction_count DESC, total_income DESC
                """,
                [project_id, *ANALYSIS_STATUSES],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        items = [dict(zip(columns, row)) for row in rows]
        with get_sqlite_connection() as conn:
            metadata = {
                str(row["account_number"]): dict(row)
                for row in conn.execute(
                    """SELECT pa.id AS account_id, pa.account_number, pa.card_number, pa.account_type, pa.account_type_confidence,
                              pa.account_type_basis, pa.verification_status, pa.owner_entity_type,
                              pa.owner_entity_id, COALESCE(pp.person_name, pc.company_name, pa.account_name, '') AS owner_name
                       FROM project_accounts pa
                       LEFT JOIN project_people pp ON pp.id = pa.owner_entity_id AND pa.owner_entity_type = 'person'
                       LEFT JOIN project_companies pc ON pc.id = pa.owner_entity_id AND pa.owner_entity_type = 'company'
                       WHERE pa.project_id = ?""",
                    (project_id,),
                ).fetchall()
            }
        for item in items:
            meta = metadata.get(str(item["account_number"]), {})
            inferred = account_identity_service.infer_account_type(meta.get("card_number") or item["account_number"], item.get("account_name"))
            code = meta.get("account_type") or inferred["code"]
            item.update({
                "account_type": code,
                "account_id": meta.get("account_id"),
                "card_number": meta.get("card_number"),
                "account_type_label": "银行账号（关联卡号）" if meta.get("card_number") and meta["card_number"] != item["account_number"] else self._account_type_label(code),
                "account_type_confidence": meta.get("account_type_confidence") or inferred["confidence"],
                "account_type_basis": meta.get("account_type_basis") or inferred["basis"],
                "ownership_status": meta.get("verification_status") or "pending",
                "owner_entity_type": meta.get("owner_entity_type"),
                "owner_entity_id": meta.get("owner_entity_id"),
                "owner_name": meta.get("owner_name") or item.get("account_name") or "待识别",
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

    def account_monthly_trend(self, project_id: str, account_number: str | None = None) -> list[dict]:
        where_account = ""
        params = [project_id, *ANALYSIS_STATUSES]
        if account_number and account_number != "未识别账户":
            account_where, account_params = analysis_scope_service.account_condition([account_number])
            where_account = f" AND {account_where}"
            params.extend(account_params)
        elif account_number == "未识别账户":
            where_account = " AND COALESCE(NULLIF(account_number, ''), '未识别账户') = ?"
            params.append(account_number)

        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT
                    STRFTIME(transaction_date, '%Y-%m') AS month,
                    SUM(COALESCE(income_amount, 0)) AS income,
                    SUM(COALESCE(expense_amount, 0)) AS expense,
                    COUNT(*) AS transaction_count
                FROM transactions
                WHERE project_id = ?
                  AND verification_status IN (?, ?)
                  AND transaction_date IS NOT NULL
                  {where_account}
                GROUP BY STRFTIME(transaction_date, '%Y-%m')
                ORDER BY month
                """,
                params,
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def counterparty_rankings(
        self,
        project_id: str,
        account_number: str | None = None,
        scope_type: str = "account",
        scope_id: str | None = None,
        include_unknown: bool = False,
        include_internal: bool = False,
        include_platform: bool = False,
    ) -> list[dict]:
        """按单个账户或人员全部账户统计，并将同一交易对象的多个账号合并。"""
        scope_accounts, internal_accounts = self._counterparty_scope_accounts(
            project_id, scope_type, scope_id or account_number
        )
        if not scope_accounts:
            return []
        account_where, account_params = analysis_scope_service.account_condition(scope_accounts)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT transaction_id, transaction_date, transaction_time,
                       COALESCE(income_amount, 0), COALESCE(expense_amount, 0),
                       counterparty_name,
                       COALESCE(NULLIF(counterparty_account, ''), counterparty_card_number) AS counterparty_account,
                       counterparty_bank,
                       transaction_summary, account_number, account_name,
                       source_file_id, source_page, source_row, balance
                FROM transactions
                WHERE project_id = ?
                  AND verification_status IN (?, ?)
                  AND {account_where}
                  AND (COALESCE(income_amount, 0) > 0 OR COALESCE(expense_amount, 0) > 0)
                """,
                [project_id, *ANALYSIS_STATUSES, *account_params],
            ).fetchall()
        registry = self._counterparty_registry(project_id)
        preferred_names = self._preferred_counterparty_names(rows)
        owner_group_keys = {
            f"entity:{entity['key']}"
            for account in internal_accounts
            if (entity := registry.get("accounts", {}).get(account))
        }

        groups: dict[str, dict] = {}
        for row in rows:
            tx_id, date, time, income, expense, raw_name, raw_account, bank, summary = row[:9]
            cp_account = self._clean_account(raw_account)
            display_name, object_type, name_source = self._counterparty_identity(raw_name, summary)
            if name_source == "original" and cp_account in preferred_names:
                display_name = preferred_names[cp_account]
                object_type = self._object_type(display_name)
            group = self._counterparty_group_identity(display_name, cp_account, registry)
            if name_source == "summary":
                group = {
                    "group_key": f"summary:{self._normalize_entity_name(display_name)}",
                    "display_name": f"{display_name}（摘要识别，待核实）",
                    "entity_id": None, "entity_type": "unknown",
                    "merge_basis": "仅从交易摘要识别人名，未与银行原始对手字段合并",
                    "merge_confidence": 0.55,
                }
                object_type = "unknown"
            is_self = bool(cp_account and cp_account in scope_accounts)
            is_internal = bool((cp_account and cp_account in internal_accounts) or group["group_key"] in owner_group_keys)
            if is_internal:
                object_type = "same_owner"
            if is_self or (is_internal and not include_internal):
                continue
            if object_type == "unknown" and not include_unknown:
                continue
            if object_type in {"platform", "channel"} and not include_platform:
                continue
            key = group["group_key"]
            item = groups.setdefault(key, {
                "group_key": key,
                "counterparty_name": group["display_name"],
                "counterparty_account": cp_account,
                "counterparty_bank": str(bank or "").strip(),
                "object_type": group.get("entity_type") or object_type,
                "name_source": name_source,
                "is_internal": is_internal,
                "entity_id": group.get("entity_id"),
                "merge_basis": group["merge_basis"],
                "merge_confidence": group["merge_confidence"],
                "transaction_count": 0,
                "income_amount": 0.0,
                "expense_amount": 0.0,
                "first_transaction_date": date,
                "last_transaction_date": date,
                "max_transaction_amount": 0.0,
                "summaries": Counter(),
                "accounts": {},
                "source_accounts": Counter(),
            })
            # 同一账号偶尔存在不同名称，优先保留明确名称，不用支付渠道覆盖真实名称。
            if item["object_type"] in {"platform", "unknown"} and object_type not in {"platform", "unknown"}:
                item["counterparty_name"] = display_name
                item["object_type"] = object_type
                item["name_source"] = name_source
            item["transaction_count"] += 1
            item["income_amount"] += float(income or 0)
            item["expense_amount"] += float(expense or 0)
            item["max_transaction_amount"] = max(item["max_transaction_amount"], float(income or 0), float(expense or 0))
            if date:
                item["first_transaction_date"] = min(item["first_transaction_date"], date) if item["first_transaction_date"] else date
                item["last_transaction_date"] = max(item["last_transaction_date"], date) if item["last_transaction_date"] else date
            clean_summary = self._short_summary(summary)
            if clean_summary:
                item["summaries"][clean_summary] += 1
            source_account = self._clean_account(row[9])
            if source_account:
                item["source_accounts"][source_account] += 1
            if cp_account:
                account_item = item["accounts"].setdefault(cp_account, {
                    "account": cp_account, "bank": str(bank or "").strip(), "count": 0,
                    "income": 0.0, "expense": 0.0,
                })
                account_item["count"] += 1
                account_item["income"] += float(income or 0)
                account_item["expense"] += float(expense or 0)

        result = []
        for item in groups.values():
            income = item.pop("income_amount")
            expense = item.pop("expense_amount")
            summaries = item.pop("summaries")
            accounts = item.pop("accounts")
            source_accounts = item.pop("source_accounts")
            common_summaries = [{"text": text, "count": count} for text, count in summaries.most_common(3)]
            direction = "both" if income > 0 and expense > 0 else "income" if income > 0 else "expense"
            result.append({
                **item,
                "income_amount": self._amount(income),
                "expense_amount": self._amount(expense),
                "net_amount": self._amount(income - expense),
                "total_amount": self._amount(income + expense),
                "max_transaction_amount": self._amount(item["max_transaction_amount"]),
                "first_transaction_date": str(item["first_transaction_date"]) if item["first_transaction_date"] else None,
                "last_transaction_date": str(item["last_transaction_date"]) if item["last_transaction_date"] else None,
                "direction": direction,
                "common_summaries": common_summaries,
                "common_summary": "；".join(entry["text"] for entry in common_summaries),
                "counterparty_accounts": [
                    {**entry, "income": self._amount(entry["income"]), "expense": self._amount(entry["expense"])}
                    for entry in sorted(accounts.values(), key=lambda value: (value["income"] + value["expense"], value["count"]), reverse=True)
                ],
                "source_accounts": [{"account": key, "count": count} for key, count in source_accounts.most_common()],
            })
        return sorted(result, key=lambda item: (float(item["total_amount"]), item["transaction_count"]), reverse=True)

    def counterparty_transactions(
        self,
        project_id: str,
        group_key: str,
        account_number: str | None = None,
        scope_type: str = "account",
        scope_id: str | None = None,
        limit: int = 300,
        offset: int = 0,
    ) -> dict:
        """返回一个交易对象汇总项对应的简要流水，供点击后核对。"""
        scope_accounts, _ = self._counterparty_scope_accounts(project_id, scope_type, scope_id or account_number)
        if not scope_accounts:
            return {"items": [], "total": 0, "limit": limit, "offset": max(offset, 0)}
        registry = self._counterparty_registry(project_id)
        with get_duckdb_connection() as conn:
            group_where, group_params = self._counterparty_detail_filter(
                conn, project_id, scope_accounts, group_key, registry,
            )
            rows = conn.execute(
                    f"""SELECT transaction_id, transaction_date, transaction_time, account_name, account_number,
                           COALESCE(income_amount, 0) AS income_amount,
                           COALESCE(expense_amount, 0) AS expense_amount, balance,
                           counterparty_name,
                           COALESCE(NULLIF(counterparty_account, ''), counterparty_card_number) AS counterparty_account,
                           counterparty_card_number, counterparty_bank, transaction_summary,
                           source_file_id, source_page, source_row
                    FROM transactions
                    WHERE project_id = ? AND verification_status IN (?, ?)
                      AND {analysis_scope_service.account_condition(scope_accounts)[0]}
                      AND (COALESCE(income_amount, 0) > 0 OR COALESCE(expense_amount, 0) > 0)
                      {group_where}
                    ORDER BY transaction_date DESC, transaction_time DESC, source_row DESC""",
                [
                    project_id,
                    *ANALYSIS_STATUSES,
                    *analysis_scope_service.account_condition(scope_accounts)[1],
                    *group_params,
                ],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        preferred_names = self._preferred_counterparty_names(
            [dict(zip(columns, row)) for row in rows]
        )
        items = []
        total = 0
        limit = max(1, min(limit, 1000))
        offset = max(offset, 0)
        for row in rows:
            item = dict(zip(columns, row))
            display_name, object_type, name_source = self._counterparty_identity(item.get("counterparty_name"), item.get("transaction_summary"))
            cp_account = self._clean_account(item.get("counterparty_account"))
            if name_source == "original" and cp_account in preferred_names:
                display_name = preferred_names[cp_account]
            identity = self._counterparty_group_identity(display_name, cp_account, registry)
            if name_source == "summary":
                identity = {**identity, "group_key": f"summary:{self._normalize_entity_name(display_name)}"}
            if identity["group_key"] != group_key:
                continue
            total += 1
            if total > offset and len(items) < limit:
                for field in ("transaction_date",):
                    if item.get(field) is not None:
                        item[field] = str(item[field])
                for field in ("income_amount", "expense_amount", "balance"):
                    if item.get(field) is not None:
                        item[field] = self._amount(float(item[field]))
                items.append(item)
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    def _counterparty_scope_accounts(self, project_id: str, scope_type: str, scope_id: str | None) -> tuple[set[str], set[str]]:
        if scope_type not in {"account", "person", "organization"}:
            raise ValueError("交易对手分析范围仅支持人员、单位组织或单个账户")
        scope = analysis_scope_service.resolve(project_id, scope_type, scope_id)
        return set(scope.accounts), set(scope.internal_accounts)

    def _counterparty_registry(self, project_id: str) -> dict:
        alias_to_entity: dict[str, dict] = {}
        entity_by_id: dict[str, dict] = {}
        account_to_entity: dict[str, dict] = {}
        entity_members: dict[str, dict[str, set[str]]] = {}
        with get_sqlite_connection() as conn:
            people = conn.execute("SELECT id, person_name, aliases FROM project_people WHERE project_id = ?", (project_id,)).fetchall()
            companies = conn.execute("SELECT id, company_name, short_name FROM project_companies WHERE project_id = ?", (project_id,)).fetchall()
            accounts = conn.execute(
                "SELECT account_number, card_number, owner_entity_type, owner_entity_id FROM project_accounts WHERE project_id = ? AND owner_entity_id IS NOT NULL",
                (project_id,),
            ).fetchall()
        for row in people:
            entity = {"id": row["id"], "name": row["person_name"], "type": "identified"}
            entity_by_id[f"person:{row['id']}"] = entity
            members = entity_members.setdefault(f"person:{row['id']}", {"accounts": set(), "names": set()})
            names = [row["person_name"]]
            try:
                names.extend(json.loads(row["aliases"] or "[]"))
            except (json.JSONDecodeError, TypeError):
                pass
            for name in names:
                normalized = self._normalize_entity_name(name)
                if normalized:
                    alias_to_entity[normalized] = {**entity, "key": f"person:{row['id']}"}
                    members["names"].add(normalized)
        for row in companies:
            entity = {"id": row["id"], "name": row["company_name"], "type": "organization"}
            entity_by_id[f"company:{row['id']}"] = entity
            members = entity_members.setdefault(f"company:{row['id']}", {"accounts": set(), "names": set()})
            for name in (row["company_name"], row["short_name"]):
                normalized = self._normalize_entity_name(name)
                if normalized:
                    alias_to_entity[normalized] = {**entity, "key": f"company:{row['id']}"}
                    members["names"].add(normalized)
        for row in accounts:
            key = f"{row['owner_entity_type']}:{row['owner_entity_id']}"
            entity = entity_by_id.get(key)
            for raw_account in (row["account_number"], row["card_number"]):
                account = self._clean_account(raw_account)
                if entity and account:
                    account_to_entity[account] = {**entity, "key": key}
                    entity_members.setdefault(key, {"accounts": set(), "names": set()})["accounts"].add(account)
        return {"aliases": alias_to_entity, "accounts": account_to_entity, "entity_members": entity_members}

    @classmethod
    def _preferred_counterparty_names(cls, rows: list) -> dict[str, str]:
        """同一对方账号出现多个户名时，以银行原始对手字段中最常见的明确名称统一分组。"""
        names: dict[str, Counter] = {}
        for row in rows:
            raw_name = row[5] if not isinstance(row, dict) else row.get("counterparty_name")
            raw_account = row[6] if not isinstance(row, dict) else row.get("counterparty_account")
            summary = row[8] if not isinstance(row, dict) else row.get("transaction_summary")
            account = cls._clean_account(raw_account)
            display_name, object_type, source = cls._counterparty_identity(raw_name, summary)
            if account and source == "original" and object_type not in {"unknown", "platform", "channel"}:
                names.setdefault(account, Counter())[display_name] += 1
        return {
            account: counter.most_common(1)[0][0]
            for account, counter in names.items() if counter
        }

    @classmethod
    def _counterparty_detail_filter(cls, conn, project_id: str, scope_accounts: set[str], group_key: str, registry: dict) -> tuple[str, list]:
        """在数据库内先缩小点击对象的候选流水，避免为打开一个侧栏读取主体的全部流水。"""
        normalized_name_sql = "LOWER(regexp_replace(replace(COALESCE(counterparty_name, ''), '有限责任公司', '有限公司'), '[^0-9A-Za-z一-龥]', '', 'g'))"
        clean_account_sql = analysis_scope_service.account_reference_expression(
            "counterparty_account", "counterparty_card_number"
        )
        if group_key.startswith("account:"):
            return f"AND {clean_account_sql} = ?", [group_key.split(":", 1)[1]]
        if group_key.startswith("entity:"):
            entity_key = group_key.split(":", 1)[1]
            members = registry.get("entity_members", {}).get(entity_key, {})
            conditions, params = [], []
            accounts = sorted(members.get("accounts", set()))
            names = sorted(members.get("names", set()))
            if accounts:
                conditions.append(f"{clean_account_sql} IN ({', '.join('?' for _ in accounts)})")
                params.extend(accounts)
            if names:
                conditions.append(f"{normalized_name_sql} IN ({', '.join('?' for _ in names)})")
                params.extend(names)
            return (f"AND ({' OR '.join(conditions)})", params) if conditions else ("AND 1 = 0", [])
        if group_key.startswith("name:"):
            normalized_name = group_key.split(":", 1)[1]
            scope_where, scope_params = analysis_scope_service.account_condition(scope_accounts)
            account_rows = conn.execute(
                f"""SELECT DISTINCT {clean_account_sql}
                    FROM transactions
                    WHERE project_id = ? AND verification_status IN (?, ?)
                      AND {scope_where}
                      AND {normalized_name_sql} = ?
                      AND {clean_account_sql} <> ''""",
                [project_id, *ANALYSIS_STATUSES, *scope_params, normalized_name],
            ).fetchall()
            linked_accounts = sorted(row[0] for row in account_rows if row[0])
            if linked_accounts:
                placeholders = ", ".join("?" for _ in linked_accounts)
                return f"AND ({normalized_name_sql} = ? OR {clean_account_sql} IN ({placeholders}))", [normalized_name, *linked_accounts]
            return f"AND {normalized_name_sql} = ?", [normalized_name]
        if group_key.startswith("summary:"):
            return "AND transaction_summary IS NOT NULL", []
        if group_key == "unknown":
            return "AND COALESCE(TRIM(counterparty_name), '') IN ('', '-', '0', '未知', '未识别')", []
        return "AND 1 = 0", []

    @classmethod
    def _counterparty_group_identity(cls, display_name: str, account: str, registry: dict) -> dict:
        normalized_name = cls._normalize_entity_name(display_name)
        entity = registry.get("accounts", {}).get(account) or registry.get("aliases", {}).get(normalized_name)
        if entity:
            return {"group_key": f"entity:{entity['key']}", "display_name": entity["name"], "entity_id": entity["id"],
                    "entity_type": entity["type"], "merge_basis": "已建档主体、别名或账户归属匹配", "merge_confidence": 1.0}
        if normalized_name and display_name != "未识别记录":
            return {"group_key": f"name:{normalized_name}", "display_name": display_name, "entity_id": None,
                    "entity_type": None, "merge_basis": "标准化名称一致", "merge_confidence": 0.82}
        if account:
            return {"group_key": f"account:{account}", "display_name": display_name, "entity_id": None,
                    "entity_type": None, "merge_basis": "对方账号一致", "merge_confidence": 0.96}
        return {"group_key": "unknown", "display_name": display_name, "entity_id": None,
                "entity_type": None, "merge_basis": "信息不足，未自动合并为真实对象", "merge_confidence": 0.0}

    @staticmethod
    def _normalize_entity_name(value) -> str:
        text = unicodedata.normalize("NFKC", str(value or "")).strip()
        text = re.sub(r"[\s·•,，。;；:：'\"“”‘’()（）\[\]【】]", "", text)
        text = text.replace("有限责任公司", "有限公司")
        return text.lower()

    @staticmethod
    def _clean_account(value) -> str:
        text = re.sub(r"[\s-]", "", str(value or ""))
        return "" if text.lower() in {"", "0", "none", "null", "nan", "-"} else text

    @staticmethod
    def _clean_name(value) -> str:
        text = re.sub(r"\s+", "", str(value or "")).strip("-—:：;；")
        return "" if text.lower() in {"", "0", "none", "null", "nan", "未知", "未识别"} else text

    @classmethod
    def _counterparty_identity(cls, raw_name, summary) -> tuple[str, str, str]:
        name = re.sub(r"\s+", "", str(raw_name or "")).strip("-—:：;；")
        invalid_names = {
            "", "0", "-", "/", "无", "未知", "未识别", "未提供", "none", "null", "nan",
            "无卡号", "无账号", "无账户", "已销户", "代理及中间业务", "代理业务", "中间业务",
        }
        platform_words = ("财付通", "支付宝", "微信支付", "微信转账", "微信零钱", "余额宝", "网联", "银联", "合众易宝", "京东支付", "快钱支付")
        cash_names = {"库存现金", "现金", "现金存入", "现金支取", "ATM取现", "柜面取现"}
        is_id_number = bool(re.fullmatch(r"\d{17}[\dXx]", name))
        if name.lower() in invalid_names or is_id_number:
            derived = cls._name_from_summary(summary)
            if derived:
                return derived, cls._object_type(derived), "summary"
            return "未识别记录", "unknown", "unknown"
        if any(word in name for word in platform_words):
            return cls._platform_name(name), "platform", "original"
        if name in cash_names:
            return "现金存取（非交易对象）", "channel", "original"
        return name, cls._object_type(name), "original"

    @staticmethod
    def _name_from_summary(summary) -> str:
        text = re.sub(r"\s+", "", str(summary or ""))
        match = re.match(r"^(?:财付通|微信支付|支付宝|合众易宝|京东支付)[-—:：](.+)$", text)
        if not match:
            return ""
        candidate = re.sub(r"(?:平台商户|特约商户)$", "", match.group(1)).strip("-—:：;；")
        generic = ("消费", "充值服务", "提现", "退款", "还款", "转账", "红包", "生活缴费", "微信零钱充值账户")
        if not candidate or candidate in generic:
            return ""
        return candidate[:80]

    @staticmethod
    def _platform_name(name: str) -> str:
        if "财付通" in name or "微信" in name: return "微信/财付通（支付渠道）"
        if "支付宝" in name or "余额宝" in name: return "支付宝/余额宝（支付渠道）"
        if "银联" in name or "网联" in name: return "银联/网联（清算渠道）"
        if "合众易宝" in name: return "合众易宝（支付渠道）"
        if "京东支付" in name: return "京东支付（支付渠道）"
        if "快钱支付" in name: return "快钱支付（支付渠道）"
        return f"{name}（支付渠道）"

    @staticmethod
    def _object_type(name: str) -> str:
        if any(word in name for word in ("有限公司", "有限责任公司", "股份", "银行", "委员会", "政府", "合作社", "中心", "学校", "医院", "基金会", "财政")):
            return "organization"
        if any(word in name for word in ("个体", "商户", "商店", "酒店", "餐厅", "药房", "超市", "经营部", "加油站")):
            return "merchant"
        return "identified"

    @staticmethod
    def _short_summary(summary) -> str:
        text = re.sub(r"\s+", " ", str(summary or "")).strip(" ;；")
        if text.lower() in {"", "none", "null", "nan", "-"}:
            return ""
        text = re.sub(r"^[A-Z]{1,3}\d{16,}", "", text).strip("-—:：,，;； ")
        categories = (
            ("微信零钱提现", "微信零钱提现"), ("微信零钱充值", "微信零钱充值"),
            ("微信转账", "微信转账"), ("微信红包", "微信红包"),
            ("支付宝余额提现", "支付宝余额提现"), ("贷款还款", "贷款还款"),
        )
        for keyword, label in categories:
            if keyword in text:
                return label
        return text[:60]


analysis_service = AnalysisService()
