from collections import defaultdict

from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.models.analysis import AnalysisContext, AnalysisMode
from app.services.analysis_scope_service import ANALYSIS_STATUSES
from app.services.public_fund_service import public_fund_service
from app.services.settings_service import settings_service
from app.services.subject_profile_service import subject_profile_service
from app.services.special_fund_context_service import special_fund_context_service
from app.services.profile_scenario_registry import profile_scenario_registry


DEFAULT_RULES_COUNT = 14


class AnalysisPreviewService:
    def preview(self, context: AnalysisContext) -> dict:
        feature_flags = self._feature_flags()
        organization_fund_policy = dict(
            settings_service.get().get("organization_fund_fact_thresholds") or {}
        )
        profile = self._subject_profile(context)
        special_fund = self._special_fund_context(context.project_id) if context.enable_special_fund_context else self._empty_fund_context("专项资金上下文已关闭")
        enhanced_requested = context.analysis_mode == AnalysisMode.SUBJECT_PROFILE_ENHANCED
        enhanced_enabled = bool(feature_flags["enable_subject_profile_enhanced_scan"])
        enhanced_profile = subject_profile_service.resolve(context.project_id, context.main_subject_id) if context.main_subject_id else None
        enhanced_profile_missing = enhanced_requested and enhanced_enabled and not enhanced_profile
        if enhanced_profile_missing:
            profile["complete"] = False
            profile["missing_fields"] = [*profile["missing_fields"], "subject_enhanced_profile"]
        elif enhanced_requested and enhanced_enabled and enhanced_profile:
            profile["complete"] = bool(enhanced_profile["complete"])
            profile["missing_fields"] = list(enhanced_profile["missing_fields"])
            scenario = profile_scenario_registry.resolve(
                enhanced_profile.get("subject_type"), enhanced_profile.get("legal_status_tags")
            )
            if not scenario:
                profile["complete"] = False
                profile["missing_fields"].append("当前主体类型尚未配置增强场景")
            elif not any(
                item.get("authority_tag") in scenario.authority_tags
                and item.get("verification_status") != "excluded"
                for item in enhanced_profile.get("authorities", [])
            ):
                profile["complete"] = False
                profile["missing_fields"].append("缺少与当前主体身份相匹配的有效职权")
            profile["related_persons_count"] = len(enhanced_profile["related_person_ids"])
            profile["controlled_accounts_count"] = len(enhanced_profile["controlled_accounts"])
            profile["controlled_companies_count"] = len(enhanced_profile["controlled_companies"])
            profile["employment_organization_account_count"] = int(
                enhanced_profile.get("employment_organization_account_count") or 0
            )
            profile["verified_employment_organization_account_count"] = int(
                enhanced_profile.get("verified_employment_organization_account_count") or 0
            )
            profile["profile_version"] = str(enhanced_profile["profile_version"])
        graph_depth = int(context.enhancement_options.get("graph_depth") or (4 if enhanced_requested else 2))
        graph_depth = min(max(graph_depth, 1), 5)
        scenario_assessments = profile_scenario_registry.assess(
            enhanced_profile,
            profile_missing_fields=profile["missing_fields"],
            special_fund_context=special_fund,
            graph_depth=graph_depth,
            organization_fund_fact_enabled=bool(feature_flags.get("enable_organization_fund_fact_detector")),
        ) if enhanced_requested else []
        return {
            "analysis_mode": context.analysis_mode.value,
            "scenario_scope": context.scenario_scope.value,
            "mode_available": not enhanced_requested or enhanced_enabled,
            "mode_unavailable_reason": "" if not enhanced_requested or enhanced_enabled else "主体身份与职权增强分析尚未在系统设置中启用",
            "default_rules_count": DEFAULT_RULES_COUNT,
            "special_fund_scenarios_count": 1 if special_fund["available"] else 0,
            "enhanced_scenarios_count": sum(
                1 for item in scenario_assessments if item["status"] == "APPLICABLE"
            ),
            "scenario_assessments": scenario_assessments,
            "main_subject_profile_complete": profile["complete"],
            "missing_profile_fields": profile["missing_fields"],
            "special_fund_context_available": special_fund["available"],
            "special_fund_context_status": special_fund["status"],
            "special_fund_context_reason": special_fund["reason"],
            "special_fund_programs": special_fund["programs"],
            "related_persons_count": profile["related_persons_count"],
            "controlled_accounts_count": profile["controlled_accounts_count"],
            "controlled_companies_count": profile["controlled_companies_count"],
            "employment_organization_account_count": profile.get("employment_organization_account_count", 0),
            "verified_employment_organization_account_count": profile.get("verified_employment_organization_account_count", 0),
            "graph_depth": graph_depth,
            "subject_enhanced_profile_present": bool(enhanced_profile),
            "subject_enhanced_profile": enhanced_profile,
            "feature_flags": feature_flags,
            "config_versions": {
                "default_rule_set": "current-compatible",
                "account_feature_version": "2.0",
                "subject_profile_version": profile["profile_version"],
                "special_fund_classifier": "embedded-public-fund-v1",
                "organization_fund_fact_policy": organization_fund_policy,
            },
        }

    @staticmethod
    def _feature_flags() -> dict:
        config = settings_service.get()
        keys = (
            "enable_subject_profile_enhanced_scan",
            "enable_organization_fund_fact_detector",
            "enable_legacy_special_fund_adapter",
            "enable_special_fund_detail_detectors",
            "enable_unified_clue_merge",
            "enable_special_fund_auto_activation",
            "enable_enhanced_result_ui",
            "enable_legacy_special_fund_compatibility_api",
        )
        return {key: bool(config.get(key, False)) for key in keys}

    @staticmethod
    def _subject_profile(context: AnalysisContext) -> dict:
        if not context.main_subject_id:
            return {
                "complete": context.analysis_mode == AnalysisMode.DEFAULT_ANALYSIS,
                "missing_fields": [] if context.analysis_mode == AnalysisMode.DEFAULT_ANALYSIS else ["main_subject_id"],
                "related_persons_count": 0,
                "controlled_accounts_count": 0,
                "controlled_companies_count": 0,
                "employment_organization_account_count": 0,
                "verified_employment_organization_account_count": 0,
                "profile_version": None,
            }
        with get_sqlite_connection() as conn:
            person = conn.execute(
                "SELECT * FROM project_people WHERE project_id = ? AND id = ?",
                (context.project_id, context.main_subject_id),
            ).fetchone()
            if not person:
                return {
                    "complete": False,
                    "missing_fields": ["main_subject_not_found"],
                    "related_persons_count": 0,
                    "controlled_accounts_count": 0,
                    "controlled_companies_count": 0,
                    "employment_organization_account_count": 0,
                    "verified_employment_organization_account_count": 0,
                    "profile_version": None,
                }
            person = dict(person)
            controlled_accounts = conn.execute(
                """
                SELECT COUNT(*) FROM project_accounts
                WHERE project_id = ? AND owner_entity_type = 'person' AND owner_entity_id = ?
                  AND verification_status != 'excluded'
                """,
                (context.project_id, context.main_subject_id),
            ).fetchone()[0]
            related_persons = conn.execute(
                """
                SELECT COUNT(DISTINCT CASE WHEN subject_id = ? THEN target_id ELSE subject_id END)
                FROM entity_relations
                WHERE project_id = ? AND verification_status != 'excluded'
                  AND ((subject_type = 'person' AND subject_id = ?) OR (target_type = 'person' AND target_id = ?))
                """,
                (context.main_subject_id, context.project_id, context.main_subject_id, context.main_subject_id),
            ).fetchone()[0]
            controlled_companies = conn.execute(
                """
                SELECT COUNT(*) FROM project_companies
                WHERE project_id = ? AND actual_controller = ? AND verification_status != 'excluded'
                """,
                (context.project_id, person["person_name"]),
            ).fetchone()[0]
        required = ("case_role", "work_unit", "job_title")
        missing = [field for field in required if not person.get(field)]
        if not person.get("is_public_official"):
            missing.append("public_duty_status")
        profile_stamp = person.get("updated_at") or person.get("created_at")
        return {
            "complete": not missing,
            "missing_fields": missing,
            "related_persons_count": int(related_persons or 0),
            "controlled_accounts_count": int(controlled_accounts or 0),
            "controlled_companies_count": int(controlled_companies or 0),
            "employment_organization_account_count": 0,
            "verified_employment_organization_account_count": 0,
            "profile_version": str(profile_stamp) if profile_stamp else None,
        }

    @staticmethod
    def _special_fund_context(project_id: str) -> dict:
        structured = special_fund_context_service.status(project_id)
        terms = (*public_fund_service.EXPLICIT_PHRASES, *public_fund_service.GOVERNMENT_ENTITIES)
        conditions = " OR ".join("POSITION(? IN COALESCE(counterparty_name, '') || ' ' || COALESCE(transaction_summary, '')) > 0" for _ in terms)
        with get_duckdb_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT income_amount, counterparty_name, transaction_summary
                FROM transactions
                WHERE project_id = ? AND verification_status IN (?, ?)
                  AND COALESCE(income_amount, 0) >= ?
                  AND ({conditions})
                """,
                [project_id, *ANALYSIS_STATUSES, public_fund_service.MIN_EXPLICIT_AMOUNT, *terms],
            ).fetchall()
        groups: dict[str, dict] = defaultdict(lambda: {"transaction_count": 0, "total_amount": 0.0})
        for income, counterparty, summary in rows:
            tags = public_fund_service.classify({
                "income_amount": income,
                "counterparty_name": counterparty,
                "transaction_summary": summary,
            })
            for tag in tags:
                groups[tag]["transaction_count"] += 1
                groups[tag]["total_amount"] += float(income or 0)
        programs = [
            {
                "context_key": tag,
                "name": tag,
                "transaction_count": value["transaction_count"],
                "total_amount": f"{value['total_amount']:.2f}",
                "context_level": "TRANSACTION_TEXT_ONLY",
                "suggested_fund_type": public_fund_service.suggest_fund_type(tag),
                "suggested_fund_source": public_fund_service.suggest_fund_source(tag),
            }
            for tag, value in sorted(groups.items())
        ]
        programs.extend({
            "context_key": item["id"],
            "name": item["fund_program_name"],
            "fund_type": item["fund_type"],
            "transaction_count": None,
            "total_amount": str(item.get("paid_amount") or item.get("allocation_amount") or 0),
            "context_level": "STRUCTURED_PROGRAM",
            "verification_status": item.get("verification_status"),
            "data_completeness": item.get("data_completeness"),
        } for item in structured["contexts"])
        if not programs:
            return AnalysisPreviewService._empty_fund_context("当前项目没有识别到明确的专项或集体资金信息")
        return {
            "available": True,
            "status": structured["status"] if structured["available"] else "INSUFFICIENT_DATA",
            "reason": "已关联结构化专项资金项目" if structured["status"] == "APPLICABLE" else "已识别交易文本中的专项或集体资金信息，但项目、批次、受益资格、审批或验收资料仍不完整",
            "programs": programs,
        }

    @staticmethod
    def _empty_fund_context(reason: str) -> dict:
        return {"available": False, "status": "NOT_APPLICABLE", "reason": reason, "programs": []}


analysis_preview_service = AnalysisPreviewService()
