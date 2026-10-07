import hashlib
from decimal import Decimal, InvalidOperation

from app.db.duckdb import get_duckdb_connection
from app.models.analysis import AnalysisContext, ScenarioScope
from app.services.account_identity_service import account_identity_service
from app.services.settings_service import settings_service


NORMAL_PURPOSE_TERMS = (
    "工资", "薪酬", "薪资", "奖金", "津贴", "补贴工资", "社保", "社会保险",
    "公积金", "个人所得税", "代扣个税", "差旅报销", "费用报销", "正常报销",
    "退款", "退回", "冲正", "撤销", "工资代发",
)


class OrganizationFundFactService:
    """从已核实任职单位账户中提取直接流向关联账户的资金事实。

    这里只描述可复核的转账事实，不认定资金违法，也不扫描普通对手账户。
    """

    SOURCE_KIND = "ORGANIZATION_FUND_DIRECT_TRANSFER"
    SOURCE_ENGINE = "ORGANIZATION_FUND_FACT_ENGINE"
    RULE_ID = "ORGANIZATION_DIRECT_TRANSFER_TO_RELATED_ACCOUNT"

    def list_facts(self, context: AnalysisContext, profile: dict, scenario) -> list[dict]:
        settings = settings_service.get()
        if not settings.get("enable_organization_fund_fact_detector"):
            return []
        if context.scenario_scope == ScenarioScope.SPECIAL_FUND_ONLY:
            return []
        organization = profile.get("employment_organization") or {}
        if organization.get("verification_status") != "verified":
            return []
        source_accounts = [
            item for item in profile.get("employment_organization_accounts", [])
            if item.get("verification_status") == "verified"
        ]
        if not source_accounts:
            return []
        organization_account_numbers = self._account_numbers(
            profile.get("employment_organization_accounts", [])
        )
        target_accounts = self._target_accounts(profile, organization.get("id"))
        if not target_accounts:
            return []

        thresholds = settings.get("organization_fund_fact_thresholds") or {}
        minimum_amount = self._decimal(thresholds.get("minimum_amount"), Decimal("50000"))
        rows = self._transactions(context.project_id, source_accounts)
        facts = []
        for row in rows:
            amount = self._decimal(row.get("expense_amount"), Decimal("0"))
            if amount < minimum_amount:
                continue
            if self._normal_purpose(row.get("transaction_summary")):
                continue
            target_numbers = self._transaction_target_numbers(row)
            # 同一单位多账户调拨不是流向关联主体；即使脏数据把该账号重复挂到
            # 关系人名下，也应以已核实的单位账户归属为准。
            if target_numbers & organization_account_numbers:
                continue
            matched_targets = {
                target_accounts[number].get("id"): target_accounts[number]
                for number in target_numbers
                if number in target_accounts
            }
            # 对方账号和银行卡号指向不同主体时先不自动生成线索，避免使用冲突字段。
            if len(matched_targets) != 1:
                continue
            target_account = next(iter(matched_targets.values()))
            source_number = account_identity_service.normalize_number(row.get("account_number"))
            if source_number in target_numbers:
                continue
            facts.append(self._build_fact(
                context=context,
                profile=profile,
                scenario=scenario,
                organization=organization,
                target_account=target_account,
                transaction=row,
                amount=amount,
                minimum_amount=minimum_amount,
            ))
        return facts

    @staticmethod
    def _account_numbers(accounts: list[dict]) -> set[str]:
        return {
            normalized
            for account in accounts
            for value in (account.get("account_number"), account.get("card_number"))
            if (normalized := account_identity_service.normalize_number(value))
        }

    @staticmethod
    def _transaction_target_numbers(transaction: dict) -> set[str]:
        return {
            normalized
            for value in (
                transaction.get("counterparty_account"),
                transaction.get("counterparty_card_number"),
            )
            if (normalized := account_identity_service.normalize_number(value))
        }

    @staticmethod
    def _target_accounts(profile: dict, organization_id: str | None) -> dict[str, dict]:
        related_people = set(profile.get("related_person_ids") or [])
        controlled_companies = set(
            profile.get("resolved_controlled_company_ids", profile.get("controlled_company_ids", [])) or []
        )
        explicit_accounts = set(profile.get("controlled_account_ids") or [])
        result: dict[str, dict] = {}
        for account in profile.get("controlled_accounts", []):
            owner_type = account.get("owner_entity_type")
            owner_id = account.get("owner_entity_id")
            if owner_type == "company" and owner_id == organization_id:
                continue
            explicit = account.get("id") in explicit_accounts
            verified = account.get("verification_status") == "verified"
            eligible = explicit or (
                verified and (
                    (owner_type == "person" and owner_id in {profile.get("person_id"), *related_people})
                    or (owner_type == "company" and owner_id in controlled_companies)
                )
            )
            if not eligible or account.get("ownership_time_status") == "expired":
                continue
            for value in (account.get("account_number"), account.get("card_number")):
                normalized = account_identity_service.normalize_number(value)
                if normalized:
                    result[normalized] = account
        return result

    @staticmethod
    def _transactions(project_id: str, source_accounts: list[dict]) -> list[dict]:
        source_numbers = sorted({
            str(value).strip()
            for item in source_accounts
            for value in (item.get("account_number"), item.get("card_number"))
            if str(value or "").strip()
        })
        if not source_numbers:
            return []
        placeholders = ",".join("?" for _ in source_numbers)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT transaction_id, source_file_id, source_page, source_row,
                       account_name, account_number, bank_name, transaction_date,
                       transaction_time, income_amount, expense_amount, balance,
                       counterparty_name, counterparty_account, counterparty_card_number,
                       counterparty_bank, transaction_summary, extraction_confidence,
                       verification_status
                FROM transactions
                WHERE project_id = ? AND (
                    REPLACE(REPLACE(COALESCE(account_number, ''), ' ', ''), '-', '') IN ({placeholders})
                    OR REPLACE(REPLACE(COALESCE(card_number, ''), ' ', ''), '-', '') IN ({placeholders})
                )
                  AND COALESCE(expense_amount, 0) > 0
                  AND COALESCE(verification_status, 'auto_pass') IN ('auto_pass', 'reviewed')
                ORDER BY transaction_date, transaction_time, transaction_id
                """,
                [project_id, *source_numbers, *source_numbers],
            ).fetchall()
            columns = [item[0] for item in conn.description]
        return [dict(zip(columns, row)) for row in rows]

    def _build_fact(
        self, *, context: AnalysisContext, profile: dict, scenario, organization: dict,
        target_account: dict, transaction: dict, amount: Decimal, minimum_amount: Decimal,
    ) -> dict:
        transaction_id = str(transaction["transaction_id"])
        fact_id = hashlib.sha256(
            f"{context.project_id}:{scenario.scenario_id}:{transaction_id}:{target_account.get('id')}".encode()
        ).hexdigest()
        source_name = organization.get("company_name") or transaction.get("account_name") or "任职单位"
        target_name = target_account.get("account_name") or transaction.get("counterparty_name") or "关联账户"
        transaction_data_confidence = min(
            max(float(transaction.get("extraction_confidence") or 0.85), 0.0), 1.0
        )
        path = {
            "level": 1,
            "transaction_ids": [transaction_id],
            "account_chain": [transaction.get("account_number"), transaction.get("counterparty_account") or target_name],
            "outflow": transaction,
            "amount": str(amount),
            "full_transaction_amount": str(amount),
            "next_account_tracked": True,
            "stop_reason": "",
        }
        return {
            "id": fact_id,
            "title": "任职单位资金直接转入关联账户",
            "description": f"{source_name}向{target_name}转出{amount:,.2f}元，收款账户已在主体画像中登记",
            "risk_level": "low",
            "confidence": 0.75,
            "flow_anomaly_score": 55.0,
            "fund_nature_confidence": 35.0,
            "transaction_data_confidence": transaction_data_confidence,
            "context_status": "APPLICABLE",
            "total_amount": amount,
            "involved_transactions": [transaction_id],
            "fact_source_kind": self.SOURCE_KIND,
            "source_engine": self.SOURCE_ENGINE,
            "source_rule_ids": [self.RULE_ID],
            "applicable_scenario_ids": [scenario.scenario_id],
            "legacy_result_id": None,
            "legacy_rule_id": None,
            "linked_default_rule_ids": [],
            "direct_paths": [path],
            "continue_trace": True,
            "supporting_fact_type": self.SOURCE_KIND,
            "missing_elements": [
                "需要核对该笔付款对应的合同、发票、审批和实际用途",
                "需要排除工资、报销、借款归还、分红或其他正常业务解释",
            ],
            "normal_explanation_candidates": [
                "真实合同项下的经营付款或者项目支出",
                "已经审批并有原始凭证的报销或备用金",
                "有借款合同和资金往来可以相互印证的借款归还",
                "有任职、薪酬决议或分配依据可以印证的工资、奖金或分红",
            ],
            "organization_id": organization.get("id"),
            "organization_name": source_name,
            "target_account_id": target_account.get("id"),
            "target_owner_entity_type": target_account.get("owner_entity_type"),
            "target_owner_entity_id": target_account.get("owner_entity_id"),
            "evidence_completeness_score": 55.0,
            "detector_thresholds": {
                "minimum_amount": str(minimum_amount),
            },
        }

    @staticmethod
    def _normal_purpose(value) -> bool:
        text = "".join(str(value or "").split()).casefold()
        return any(term.casefold() in text for term in NORMAL_PURPOSE_TERMS)

    @staticmethod
    def _decimal(value, default: Decimal) -> Decimal:
        try:
            return Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return default


organization_fund_fact_service = OrganizationFundFactService()
