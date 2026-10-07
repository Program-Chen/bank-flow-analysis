from dataclasses import dataclass, field
from enum import Enum


class SubjectType(str, Enum):
    GOVERNMENT_LEADER = "GOVERNMENT_LEADER"
    GOVERNMENT_STAFF = "GOVERNMENT_STAFF"
    STATE_OWNED_ENTERPRISE_MANAGER = "STATE_OWNED_ENTERPRISE_MANAGER"
    STATE_OWNED_ENTERPRISE_STAFF = "STATE_OWNED_ENTERPRISE_STAFF"
    PUBLIC_INSTITUTION_MANAGER = "PUBLIC_INSTITUTION_MANAGER"
    VILLAGE_SECRETARY = "VILLAGE_SECRETARY"
    VILLAGE_DIRECTOR = "VILLAGE_DIRECTOR"
    GRASSROOTS_ORGANIZATION_MANAGER = "GRASSROOTS_ORGANIZATION_MANAGER"
    NON_STATE_ENTERPRISE_MANAGER = "NON_STATE_ENTERPRISE_MANAGER"
    BRIBERY_GIVER = "BRIBERY_GIVER"
    INTERMEDIARY = "INTERMEDIARY"
    RELATED_PERSON = "RELATED_PERSON"
    OTHER = "OTHER"


SUBJECT_TYPE_LABELS = {
    "GOVERNMENT_LEADER": "政府部门领导干部",
    "GOVERNMENT_STAFF": "政府部门工作人员",
    "STATE_OWNED_ENTERPRISE_MANAGER": "国有企业管理人员",
    "STATE_OWNED_ENTERPRISE_STAFF": "国有企业工作人员",
    "PUBLIC_INSTITUTION_MANAGER": "事业单位管理人员",
    "VILLAGE_SECRETARY": "村支书",
    "VILLAGE_DIRECTOR": "村主任",
    "GRASSROOTS_ORGANIZATION_MANAGER": "基层组织管理人员",
    "NON_STATE_ENTERPRISE_MANAGER": "非国有企业管理人员",
    "BRIBERY_GIVER": "可能的利益输送方",
    "INTERMEDIARY": "中间人",
    "RELATED_PERSON": "关联人员",
    "OTHER": "其他",
}


AUTHORITY_TAG_DEFINITIONS = (
    ("决策审批", "MAJOR_DECISION", "重大事项决策"),
    ("决策审批", "ADMINISTRATIVE_APPROVAL", "行政审批"),
    ("决策审批", "ADMINISTRATIVE_LICENSE", "行政许可"),
    ("执法监管", "LAW_ENFORCEMENT", "行政执法"),
    ("执法监管", "PENALTY_DISCRETION", "处罚裁量"),
    ("工程采购", "PROJECT_APPROVAL", "工程项目审批"),
    ("工程采购", "BIDDING", "招投标管理"),
    ("工程采购", "PROCUREMENT", "采购管理"),
    ("工程采购", "CONTRACT_SIGNING", "合同签订"),
    ("工程采购", "PROJECT_PAYMENT_APPROVAL", "工程款审核"),
    ("资金管理", "FISCAL_FUND_ALLOCATION", "财政资金拨付"),
    ("资金管理", "SPECIAL_FUND_APPROVAL", "专项资金审批"),
    ("资金管理", "SPECIAL_FUND_DISTRIBUTION", "专项资金发放"),
    ("资金管理", "SPECIAL_FUND_ACCEPTANCE", "专项资金验收"),
    ("资金管理", "REIMBURSEMENT_APPROVAL", "报销审批"),
    ("资金管理", "CASH_MANAGEMENT", "现金管理"),
    ("资金管理", "BANK_ACCOUNT_MANAGEMENT", "银行账户管理"),
    ("资产资源", "STATE_ASSET_DISPOSAL", "国有资产处置"),
    ("资产资源", "COLLECTIVE_ASSET_DISPOSAL", "集体资产处置"),
    ("资产资源", "LAND_ACQUISITION", "土地征收"),
    ("民生资金", "COMPENSATION_REVIEW", "补偿审核"),
    ("民生资金", "SUBSIDY_REVIEW", "补贴审核"),
    ("民生资金", "RELIEF_FUND_MANAGEMENT", "救助资金管理"),
    ("人事管理", "PERSONNEL_APPOINTMENT", "人员任免"),
    ("人事管理", "PROMOTION", "晋升管理"),
    ("人事管理", "RECRUITMENT", "招录招聘"),
    ("经营管理", "LOAN_APPROVAL", "贷款审批"),
    ("经营管理", "INVESTMENT_DECISION", "投资决策"),
    ("经营管理", "SUPPLIER_SELECTION", "供应商选择"),
    ("经营管理", "PRICE_DECISION", "价格决定"),
    ("内部管理", "FINANCIAL_SUPERVISION", "财务监督"),
    ("内部管理", "SEAL_MANAGEMENT", "印章管理"),
)

RESOURCE_TAG_DEFINITIONS = (
    ("资金资产", "PUBLIC_FUNDS", "公共资金"),
    ("资金资产", "FISCAL_SPECIAL_FUNDS", "财政专项资金"),
    ("资金资产", "STATE_OWNED_FUNDS", "国有资金"),
    ("资金资产", "STATE_OWNED_ASSETS", "国有资产"),
    ("资金资产", "UNIT_FUNDS", "单位资金"),
    ("资金资产", "COLLECTIVE_FUNDS", "集体资金"),
    ("资金资产", "COLLECTIVE_ASSETS", "集体资产"),
    ("专项民生", "LAND_COMPENSATION_FUNDS", "征地补偿资金"),
    ("专项民生", "RELIEF_FUNDS", "救助资金"),
    ("专项民生", "SUBSIDY_FUNDS", "补助补贴资金"),
    ("专项民生", "RURAL_REVITALIZATION_FUNDS", "乡村振兴资金"),
    ("专项民生", "POVERTY_ALLEVIATION_FUNDS", "扶贫资金"),
    ("项目经营", "PROJECT_FUNDS", "工程项目资金"),
    ("项目经营", "PROCUREMENT_BUDGET", "采购预算"),
    ("项目经营", "SUPPLIER_RESOURCES", "供应商资源"),
    ("项目经营", "CONTRACT_RESOURCES", "合同资源"),
    ("其他资源", "LAND_RESOURCES", "土地资源"),
    ("其他资源", "PERSONNEL_RESOURCES", "人事资源"),
    ("其他资源", "LICENSE_RESOURCES", "行政许可资源"),
    ("其他资源", "PENALTY_RESOURCES", "行政处罚资源"),
    ("其他资源", "LOAN_RESOURCES", "贷款资源"),
)

AUTHORITY_TAGS = frozenset(item[1] for item in AUTHORITY_TAG_DEFINITIONS)
RESOURCE_TAGS = frozenset(item[1] for item in RESOURCE_TAG_DEFINITIONS)

# The first vertical slice still focuses on project and special-fund powers.
PROJECT_AUTHORITY_TAGS = {
    "PROJECT_APPROVAL", "BIDDING", "PROCUREMENT", "CONTRACT_SIGNING",
    "PROJECT_PAYMENT_APPROVAL", "FISCAL_FUND_ALLOCATION", "SPECIAL_FUND_APPROVAL",
    "SPECIAL_FUND_DISTRIBUTION", "SPECIAL_FUND_ACCEPTANCE", "FINANCIAL_SUPERVISION",
}

PROJECT_RESOURCE_TAGS = {
    "PUBLIC_FUNDS", "FISCAL_SPECIAL_FUNDS", "STATE_OWNED_FUNDS", "UNIT_FUNDS",
    "COLLECTIVE_FUNDS", "PROJECT_FUNDS", "PROCUREMENT_BUDGET", "SUPPLIER_RESOURCES",
    "CONTRACT_RESOURCES",
}


def subject_profile_option_catalog() -> dict:
    def grouped(definitions: tuple[tuple[str, str, str], ...]) -> list[dict]:
        groups: dict[str, list[dict]] = {}
        for category, value, label in definitions:
            groups.setdefault(category, []).append({"value": value, "label": label})
        return [{"label": label, "options": options} for label, options in groups.items()]

    return {
        "subject_types": [
            {"value": value.value, "label": SUBJECT_TYPE_LABELS[value.value]}
            for value in SubjectType
        ],
        "authority_groups": grouped(AUTHORITY_TAG_DEFINITIONS),
        "resource_groups": grouped(RESOURCE_TAG_DEFINITIONS),
    }


@dataclass(frozen=True)
class SubjectEnhancedProfile:
    id: str
    project_id: str
    person_id: str
    profile_version: int
    subject_type: str
    position_name: str | None
    role_start_date: str | None
    role_end_date: str | None
    public_duty_status: str | None
    verification_status: str
    authority_periods: list[dict] = field(default_factory=list)
    resource_periods: list[dict] = field(default_factory=list)
    duty_events: list[dict] = field(default_factory=list)
    related_person_ids: list[str] = field(default_factory=list)
    controlled_account_ids: list[str] = field(default_factory=list)
    controlled_company_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class EnhancedClue:
    id: str
    clue_fingerprint: str
    project_id: str
    analysis_config_snapshot_id: str
    main_subject_id: str
    subject_profile_id: str
    subject_profile_version: int
    scenario_id: str
    title: str
    output_label: str
    priority_score: float
    existing_base_score: float
    enhanced_score: float
    source_engines: list[str]
    source_rule_ids: list[str]
    legacy_result_ids: list[str]
    enhancement_reasons: list[str]
    authority_context: list[dict]
    fund_nature_context: dict
    duty_event_context: list[dict]
    scores: dict
    transactions: list[str]
    fund_paths: list[dict]
    related_entities: list[dict]
    related_events: list[str]
    supporting_facts: list[dict]
    counterevidence: list[dict]
    missing_elements: list[str]
    normal_explanations: list[str]
