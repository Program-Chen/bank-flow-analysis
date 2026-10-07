from dataclasses import dataclass

from app.models.enhanced_analysis import PROJECT_AUTHORITY_TAGS, PROJECT_RESOURCE_TAGS


@dataclass(frozen=True)
class ProfileScenario:
    scenario_id: str
    family: str
    subject_types: frozenset[str]
    authority_tags: frozenset[str]
    resource_tags: frozenset[str]
    accepted_fund_types: frozenset[str]
    title: str
    output_label: str
    authority_description: str
    path_description: str
    enhancement_reason: str
    legal_applicability_score: float


ALL_SPECIAL_FUND_TYPES = frozenset({
    "LAND_COMPENSATION", "RELIEF_FUNDS", "DISASTER_RELIEF", "SOCIAL_ASSISTANCE",
    "SUBSIDY_FUNDS", "AGRICULTURAL_SUBSIDY", "RURAL_REVITALIZATION",
    "POVERTY_ALLEVIATION", "PROJECT_CONSTRUCTION_FUNDS", "RESEARCH_FUNDS",
    "EDUCATION_FUNDS", "MEDICAL_FUNDS", "SOCIAL_SECURITY_FUNDS",
    "STATE_ASSET_OPERATION_FUNDS", "SOE_PROJECT_FUNDS", "COLLECTIVE_FUNDS",
    "OTHER_SPECIAL_FUNDS",
})


GOVERNMENT_SCENARIO = ProfileScenario(
    scenario_id="GOVERNMENT_PROJECT_FUND_TO_RELATED_ACCOUNT",
    family="GOVERNMENT_PUBLIC_FUNDS",
    subject_types=frozenset({"GOVERNMENT_LEADER", "GOVERNMENT_STAFF"}),
    authority_tags=frozenset(PROJECT_AUTHORITY_TAGS),
    resource_tags=frozenset(PROJECT_RESOURCE_TAGS),
    accepted_fund_types=ALL_SPECIAL_FUND_TYPES,
    title="专项/集体资金流向关系人账户待核对",
    output_label="主体职权相关资金路径线索",
    authority_description="主要对象在调查期间具有与工程、财政或专项资金有关的职权",
    path_description="专项/集体资金入账后，系统在已导入流水中发现资金流向主要对象或关系人账户",
    enhancement_reason="专项/集体资金路径进入主要对象或关系人账户",
    legal_applicability_score=80.0,
)

SOE_SCENARIO = ProfileScenario(
    scenario_id="SOE_FUNDS_TO_RELATED_ACCOUNT",
    family="STATE_OWNED_ENTERPRISE_FUNDS",
    subject_types=frozenset({"STATE_OWNED_ENTERPRISE_MANAGER", "STATE_OWNED_ENTERPRISE_STAFF"}),
    authority_tags=frozenset({
        "PROJECT_APPROVAL", "BIDDING", "PROCUREMENT", "SUPPLIER_SELECTION",
        "CONTRACT_SIGNING", "PROJECT_PAYMENT_APPROVAL", "INVESTMENT_DECISION",
        "STATE_ASSET_DISPOSAL", "FINANCIAL_SUPERVISION",
    }),
    resource_tags=frozenset({
        "STATE_OWNED_FUNDS", "STATE_OWNED_ASSETS", "UNIT_FUNDS", "PROJECT_FUNDS",
        "PROCUREMENT_BUDGET", "SUPPLIER_RESOURCES", "CONTRACT_RESOURCES",
    }),
    accepted_fund_types=frozenset({
        "PROJECT_CONSTRUCTION_FUNDS", "RESEARCH_FUNDS", "STATE_ASSET_OPERATION_FUNDS",
        "SOE_PROJECT_FUNDS", "OTHER_SPECIAL_FUNDS",
    }),
    title="国企项目或单位资金流向关系人账户待核对",
    output_label="国企职权相关资金路径线索",
    authority_description="主要对象在调查期间参与国企采购、供应商选择、合同、项目付款或国有资产管理",
    path_description="带有专项、项目或单位资金信息的款项进入后，系统发现资金流向主要对象、关系人或明确控制账户",
    enhancement_reason="国企项目或单位资金路径进入主要对象、关系人或控制账户",
    legal_applicability_score=70.0,
)

PUBLIC_INSTITUTION_SCENARIO = ProfileScenario(
    scenario_id="PUBLIC_INSTITUTION_FUNDS_TO_RELATED_ACCOUNT",
    family="PUBLIC_INSTITUTION_FUNDS",
    subject_types=frozenset({"PUBLIC_INSTITUTION_MANAGER"}),
    authority_tags=frozenset({
        "PROJECT_APPROVAL", "BIDDING", "PROCUREMENT", "SUPPLIER_SELECTION",
        "CONTRACT_SIGNING", "PROJECT_PAYMENT_APPROVAL", "FISCAL_FUND_ALLOCATION",
        "SPECIAL_FUND_APPROVAL", "SPECIAL_FUND_DISTRIBUTION", "SPECIAL_FUND_ACCEPTANCE",
        "REIMBURSEMENT_APPROVAL", "CASH_MANAGEMENT", "BANK_ACCOUNT_MANAGEMENT",
        "STATE_ASSET_DISPOSAL", "FINANCIAL_SUPERVISION",
    }),
    resource_tags=frozenset({
        "PUBLIC_FUNDS", "FISCAL_SPECIAL_FUNDS", "STATE_OWNED_FUNDS", "STATE_OWNED_ASSETS",
        "UNIT_FUNDS", "PROJECT_FUNDS", "PROCUREMENT_BUDGET", "SUPPLIER_RESOURCES",
        "CONTRACT_RESOURCES",
    }),
    accepted_fund_types=frozenset({
        "PROJECT_CONSTRUCTION_FUNDS", "RESEARCH_FUNDS", "EDUCATION_FUNDS",
        "MEDICAL_FUNDS", "SOCIAL_SECURITY_FUNDS", "OTHER_SPECIAL_FUNDS",
    }),
    title="事业单位项目、采购或专项资金流向关联账户待核对",
    output_label="事业单位职权相关资金路径线索",
    authority_description="主要对象在调查期间参与事业单位项目、采购、合同、付款、报销、专项资金或国有资产管理",
    path_description="事业单位项目、采购、专项或单位资金进入后，系统发现资金流向主要对象、关系人或明确控制账户",
    enhancement_reason="事业单位项目、采购或专项资金路径进入主要对象、关系人或控制账户",
    legal_applicability_score=75.0,
)

NON_STATE_ENTERPRISE_SCENARIO = ProfileScenario(
    scenario_id="NON_STATE_ENTERPRISE_RESTRICTED_FUNDS_TO_RELATED_ACCOUNT",
    family="NON_STATE_ENTERPRISE_RESTRICTED_FUNDS",
    subject_types=frozenset({"NON_STATE_ENTERPRISE_MANAGER"}),
    authority_tags=frozenset({
        "MAJOR_DECISION", "BIDDING", "PROCUREMENT", "SUPPLIER_SELECTION",
        "CONTRACT_SIGNING", "PROJECT_PAYMENT_APPROVAL", "REIMBURSEMENT_APPROVAL",
        "CASH_MANAGEMENT", "BANK_ACCOUNT_MANAGEMENT", "INVESTMENT_DECISION",
        "PRICE_DECISION", "FINANCIAL_SUPERVISION", "SEAL_MANAGEMENT",
    }),
    resource_tags=frozenset({
        "UNIT_FUNDS", "PROJECT_FUNDS", "PROCUREMENT_BUDGET", "SUPPLIER_RESOURCES",
        "CONTRACT_RESOURCES", "LOAN_RESOURCES",
    }),
    accepted_fund_types=frozenset({
        "PROJECT_CONSTRUCTION_FUNDS", "RESEARCH_FUNDS", "SOE_PROJECT_FUNDS",
        "OTHER_SPECIAL_FUNDS",
    }),
    title="企业项目或受限用途资金流向关联账户待核对",
    output_label="企业管理职责相关资金路径线索",
    authority_description="主要对象在调查期间参与企业决策、采购、合同、项目付款、投资或财务管理",
    path_description="企业取得项目、补助或其他受限用途资金后，系统发现资金流向主要对象、关系人或明确控制账户",
    enhancement_reason="企业项目或受限用途资金路径进入主要对象、关系人或控制账户",
    legal_applicability_score=45.0,
)

VILLAGE_GOVERNMENT_SCENARIO = ProfileScenario(
    scenario_id="VILLAGE_GOVERNMENT_ASSIST_FUND_TO_RELATED_ACCOUNT",
    family="VILLAGE_ASSIST_GOVERNMENT",
    subject_types=frozenset({"VILLAGE_SECRETARY", "VILLAGE_DIRECTOR", "GRASSROOTS_ORGANIZATION_MANAGER"}),
    authority_tags=frozenset({
        "FISCAL_FUND_ALLOCATION", "SPECIAL_FUND_APPROVAL", "SPECIAL_FUND_DISTRIBUTION",
        "SPECIAL_FUND_ACCEPTANCE", "LAND_ACQUISITION", "COMPENSATION_REVIEW",
        "SUBSIDY_REVIEW", "RELIEF_FUND_MANAGEMENT", "FINANCIAL_SUPERVISION",
    }),
    resource_tags=frozenset({
        "PUBLIC_FUNDS", "FISCAL_SPECIAL_FUNDS", "LAND_COMPENSATION_FUNDS", "RELIEF_FUNDS",
        "SUBSIDY_FUNDS", "RURAL_REVITALIZATION_FUNDS", "POVERTY_ALLEVIATION_FUNDS",
    }),
    accepted_fund_types=frozenset({
        "LAND_COMPENSATION", "RELIEF_FUNDS", "DISASTER_RELIEF", "SOCIAL_ASSISTANCE",
        "SUBSIDY_FUNDS", "AGRICULTURAL_SUBSIDY", "RURAL_REVITALIZATION",
        "POVERTY_ALLEVIATION", "PROJECT_CONSTRUCTION_FUNDS", "OTHER_SPECIAL_FUNDS",
    }),
    title="补偿、补助或救助资金流向关联账户待核对",
    output_label="协助政府管理事项资金路径线索",
    authority_description="主要对象在调查期间协助政府审核或发放补偿、补助、救助等资金",
    path_description="补偿、补助、救助或其他政府专项资金进入后，系统发现资金流向主要对象、关系人或明确控制账户",
    enhancement_reason="协助政府管理的资金路径进入主要对象、关系人或控制账户",
    legal_applicability_score=80.0,
)

VILLAGE_COLLECTIVE_SCENARIO = ProfileScenario(
    scenario_id="VILLAGE_COLLECTIVE_FUND_TO_RELATED_ACCOUNT",
    family="VILLAGE_COLLECTIVE_AFFAIRS",
    subject_types=frozenset({"VILLAGE_SECRETARY", "VILLAGE_DIRECTOR", "GRASSROOTS_ORGANIZATION_MANAGER"}),
    authority_tags=frozenset({
        "PROJECT_APPROVAL", "PROJECT_PAYMENT_APPROVAL", "COLLECTIVE_ASSET_DISPOSAL",
        "CASH_MANAGEMENT", "BANK_ACCOUNT_MANAGEMENT", "CONTRACT_SIGNING",
        "BIDDING", "PROCUREMENT", "FINANCIAL_SUPERVISION",
    }),
    resource_tags=frozenset({
        "COLLECTIVE_FUNDS", "COLLECTIVE_ASSETS", "PROJECT_FUNDS", "CONTRACT_RESOURCES",
        "SUPPLIER_RESOURCES",
    }),
    accepted_fund_types=frozenset({
        "COLLECTIVE_FUNDS", "PROJECT_CONSTRUCTION_FUNDS", "RURAL_REVITALIZATION",
        "OTHER_SPECIAL_FUNDS",
    }),
    title="村集体资金或资产收益流向关联账户待核对",
    output_label="村集体事务资金路径线索",
    authority_description="主要对象在调查期间参与村集体资金、资产、工程或合同管理",
    path_description="村集体资金、资产收益或村级工程款进入后，系统发现资金流向主要对象、关系人或明确控制账户",
    enhancement_reason="村集体事务资金路径进入主要对象、关系人或控制账户",
    legal_applicability_score=70.0,
)

VILLAGE_SCENARIO = ProfileScenario(
    scenario_id="VILLAGE_PUBLIC_COLLECTIVE_FUND_TO_RELATED_ACCOUNT",
    family="VILLAGE_PUBLIC_COLLECTIVE_FUNDS",
    subject_types=frozenset({"VILLAGE_SECRETARY", "VILLAGE_DIRECTOR", "GRASSROOTS_ORGANIZATION_MANAGER"}),
    authority_tags=frozenset({
        "PROJECT_APPROVAL", "PROJECT_PAYMENT_APPROVAL", "FISCAL_FUND_ALLOCATION",
        "SPECIAL_FUND_APPROVAL", "SPECIAL_FUND_DISTRIBUTION", "SPECIAL_FUND_ACCEPTANCE",
        "COLLECTIVE_ASSET_DISPOSAL", "LAND_ACQUISITION", "COMPENSATION_REVIEW",
        "SUBSIDY_REVIEW", "RELIEF_FUND_MANAGEMENT", "CASH_MANAGEMENT",
        "BANK_ACCOUNT_MANAGEMENT", "FINANCIAL_SUPERVISION",
    }),
    resource_tags=frozenset({
        "PUBLIC_FUNDS", "FISCAL_SPECIAL_FUNDS", "COLLECTIVE_FUNDS", "COLLECTIVE_ASSETS",
        "LAND_COMPENSATION_FUNDS", "RELIEF_FUNDS", "SUBSIDY_FUNDS",
        "RURAL_REVITALIZATION_FUNDS", "POVERTY_ALLEVIATION_FUNDS", "PROJECT_FUNDS",
    }),
    accepted_fund_types=frozenset({
        "LAND_COMPENSATION", "RELIEF_FUNDS", "DISASTER_RELIEF", "SOCIAL_ASSISTANCE",
        "SUBSIDY_FUNDS", "AGRICULTURAL_SUBSIDY", "RURAL_REVITALIZATION",
        "POVERTY_ALLEVIATION", "PROJECT_CONSTRUCTION_FUNDS", "COLLECTIVE_FUNDS",
        "OTHER_SPECIAL_FUNDS",
    }),
    title="补偿、补助或村集体资金流向关联账户待核对",
    output_label="村级公共或集体资金路径线索",
    authority_description="主要对象在调查期间参与补偿、补助、救助、村级工程或集体资金管理",
    path_description="补偿、补助、专项或村集体资金进入后，系统发现资金流向主要对象、关系人或明确控制账户",
    enhancement_reason="补偿、补助或村集体资金路径进入主要对象、关系人或控制账户",
    legal_applicability_score=75.0,
)


class ProfileScenarioRegistry:
    def __init__(self) -> None:
        self._base_scenarios = (
            GOVERNMENT_SCENARIO, SOE_SCENARIO, PUBLIC_INSTITUTION_SCENARIO,
            NON_STATE_ENTERPRISE_SCENARIO,
        )
        self._village_subject_types = VILLAGE_SCENARIO.subject_types
        self._scenarios = (
            GOVERNMENT_SCENARIO, SOE_SCENARIO, PUBLIC_INSTITUTION_SCENARIO,
            NON_STATE_ENTERPRISE_SCENARIO, VILLAGE_GOVERNMENT_SCENARIO,
            VILLAGE_COLLECTIVE_SCENARIO, VILLAGE_SCENARIO,
        )

    def resolve(
        self,
        subject_type: str | None,
        legal_status_tags: list[str] | tuple[str, ...] | None = None,
    ) -> ProfileScenario | None:
        if subject_type in self._village_subject_types:
            tags = set(legal_status_tags or [])
            if "ASSIST_GOV_ADMINISTRATION" in tags:
                return VILLAGE_GOVERNMENT_SCENARIO
            if "MANAGE_VILLAGE_COLLECTIVE_AFFAIRS" in tags:
                return VILLAGE_COLLECTIVE_SCENARIO
            return VILLAGE_SCENARIO
        return next((item for item in self._base_scenarios if subject_type in item.subject_types), None)

    def applicable_count(
        self,
        subject_type: str | None,
        legal_status_tags: list[str] | tuple[str, ...] | None = None,
    ) -> int:
        return 1 if self.resolve(subject_type, legal_status_tags) else 0

    @staticmethod
    def supports_fund_context(scenario: ProfileScenario, fund_context: dict | None) -> bool:
        if not fund_context:
            return True
        fund_type = str(fund_context.get("fund_type") or "").strip()
        return not fund_type or fund_type in scenario.accepted_fund_types

    @staticmethod
    def _structured_fund_types(special_fund_context: dict | None) -> set[str]:
        return {
            str(item.get("fund_type") or "").strip()
            for item in (special_fund_context or {}).get("programs", [])
            if item.get("context_level") == "STRUCTURED_PROGRAM" and item.get("fund_type")
        }

    def assess(
        self,
        profile: dict | None,
        *,
        profile_missing_fields: list[str] | None = None,
        special_fund_context: dict | None = None,
        graph_depth: int = 4,
        organization_fund_fact_enabled: bool = False,
    ) -> list[dict]:
        if not profile:
            return []
        scenario = self.resolve(profile.get("subject_type"), profile.get("legal_status_tags"))
        if not scenario:
            return [{
                "scenario_id": "UNSUPPORTED_SUBJECT_PROFILE",
                "scenario_family": "SUBJECT_PROFILE",
                "name": "主体身份与职权增强扫描",
                "status": "NOT_APPLICABLE",
                "reason": "当前主体类型尚未配置对应的增强扫描场景",
                "matched_authority_tags": [],
                "matched_resource_tags": [],
                "matched_fund_types": [],
                "incompatible_fund_types": [],
                "accepted_fund_types": [],
                "missing_requirements": ["需核对主体类型或补充对应场景配置"],
                "warnings": [],
                "graph_depth": graph_depth,
                "fund_context_status": (special_fund_context or {}).get("status", "NOT_APPLICABLE"),
            }]

        authorities = [
            str(item.get("authority_tag"))
            for item in profile.get("authorities", [])
            if item.get("authority_tag") in scenario.authority_tags
            and item.get("verification_status") != "excluded"
        ]
        resources = [
            str(item.get("resource_tag"))
            for item in profile.get("resources", [])
            if item.get("resource_tag") in scenario.resource_tags
            and item.get("verification_status") != "excluded"
        ]
        missing = list(dict.fromkeys(profile_missing_fields or []))
        if not authorities:
            missing.append("缺少与当前主体身份相匹配的有效职权")
        fund_context = special_fund_context or {"available": False, "status": "NOT_APPLICABLE"}
        organization_fact_ready = bool(
            organization_fund_fact_enabled
            and profile.get("employment_organization")
            and profile.get("verified_employment_organization_account_count")
        )
        structured_fund_types = self._structured_fund_types(fund_context)
        matched_fund_types = structured_fund_types & set(scenario.accepted_fund_types)
        incompatible_fund_types = structured_fund_types - set(scenario.accepted_fund_types)
        if not fund_context.get("available") and not organization_fact_ready:
            missing.append("当前项目没有可供追踪的专项或集体资金信息")
        elif structured_fund_types and not matched_fund_types and not organization_fact_ready:
            missing.append("当前已登记资金类型不适用于所选主体增强场景")
        elif not structured_fund_types and not organization_fact_ready:
            missing.append("尚未通过结构化项目资料确认资金具体类型")
        missing = list(dict.fromkeys(missing))
        warnings = []
        if fund_context.get("status") == "INSUFFICIENT_DATA" and fund_context.get("available"):
            warnings.append("专项资金项目、批次、受益资格或审批材料仍不完整，分析结果只能作为待核对线索")
        if not resources:
            warnings.append("尚未确认与本场景相匹配的管理资金或资源，不因此直接阻断扫描")
        if organization_fact_ready:
            warnings.append("将同时检查已核实任职单位账户直接流向本人、关系人或控制单位账户的较大金额交易")
        if profile.get("subject_type") in {
            "STATE_OWNED_ENTERPRISE_MANAGER", "STATE_OWNED_ENTERPRISE_STAFF",
            "PUBLIC_INSTITUTION_MANAGER",
        } and not profile.get("verified_employment_organization_account_count"):
            warnings.append("尚未关联并核实任职单位对公账户，当前只能依据已确认的专项资金事实扫描")

        if incompatible_fund_types:
            warnings.append("部分已登记资金类型不适用于当前主体增强场景，系统不会据此生成身份增强线索")

        if structured_fund_types and not matched_fund_types and not organization_fact_ready:
            status = "NOT_APPLICABLE"
            reason = "当前已登记资金类型与所选主体增强场景不匹配"
        elif not fund_context.get("available") and not organization_fact_ready and not any(
            item != "当前项目没有可供追踪的专项或集体资金信息" for item in missing
        ):
            status = "NOT_APPLICABLE"
            reason = "主体和职权已匹配，但当前项目没有可供深度追踪的专项或集体资金"
        elif missing:
            status = "INSUFFICIENT_DATA"
            reason = "运行本场景前还需补充：" + "；".join(missing)
        else:
            status = "APPLICABLE"
            reason = (
                "主体类型、调查期间有效职权和已核实任职单位账户已形成可扫描组合"
                if organization_fact_ready and not fund_context.get("available")
                else "主体类型、调查期间有效职权和项目内资金信息已形成可扫描组合"
            )
        return [{
            "scenario_id": scenario.scenario_id,
            "scenario_family": scenario.family,
            "name": scenario.output_label,
            "status": status,
            "reason": reason,
            "matched_authority_tags": sorted(set(authorities)),
            "matched_resource_tags": sorted(set(resources)),
            "matched_fund_types": sorted(matched_fund_types),
            "incompatible_fund_types": sorted(incompatible_fund_types),
            "accepted_fund_types": sorted(scenario.accepted_fund_types),
            "missing_requirements": missing,
            "warnings": warnings,
            "graph_depth": graph_depth,
            "fund_context_status": fund_context.get("status", "NOT_APPLICABLE"),
            "organization_fund_fact_ready": organization_fact_ready,
        }]

    @property
    def supported_subject_types(self) -> frozenset[str]:
        return frozenset(subject_type for item in self._scenarios for subject_type in item.subject_types)


profile_scenario_registry = ProfileScenarioRegistry()
