from collections import Counter

from app.models.analysis import AnalysisContext
from app.services.legacy_special_fund_adapter import legacy_special_fund_adapter
from app.services.organization_fund_fact_service import organization_fund_fact_service


class ProfileFundingFactService:
    """为主体增强扫描提供统一的资金事实入口。

    当前只复用已经落库的旧专项资金适配器结果。后续新增单位资金等事实
    检测器时，应在这里汇总，不让主体增强服务直接依赖某个检测引擎。
    """

    SPECIAL_FUND_SOURCE = "SPECIAL_FUND_ANOMALY"

    def list_facts(
        self,
        context: AnalysisContext,
        analysis_config_snapshot_id: str,
        *,
        profile: dict | None = None,
        scenario=None,
    ) -> list[dict]:
        facts: list[dict] = []
        for item in legacy_special_fund_adapter.list_anomalies(
            context.project_id, analysis_config_snapshot_id
        ):
            if item.get("result_origin") != "LEGACY_ADAPTER":
                continue
            facts.append({
                **item,
                "fact_source_kind": self.SPECIAL_FUND_SOURCE,
                "applicable_scenario_ids": [],
            })
        if profile and scenario:
            facts.extend(organization_fund_fact_service.list_facts(context, profile, scenario))
        return facts

    @staticmethod
    def source_counts(facts: list[dict]) -> dict[str, int]:
        counts = Counter(
            str(item.get("fact_source_kind") or "UNKNOWN") for item in facts
        )
        return dict(sorted(counts.items()))


profile_funding_fact_service = ProfileFundingFactService()
