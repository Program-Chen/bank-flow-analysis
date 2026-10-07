import hashlib
import json
from time import perf_counter

from app.models.analysis import AnalysisContext, AnalysisMode, ScenarioScope
from app.services.analysis_config_service import analysis_config_service
from app.services.analysis_preview_service import analysis_preview_service
from app.services.log_service import write_operation_log
from app.services.risk_service import DEFAULT_RISK_PARAMS, risk_service


class AnalysisOrchestrator:
    def build_context(
        self,
        project_id: str,
        *,
        analysis_mode: AnalysisMode | str = AnalysisMode.DEFAULT_ANALYSIS,
        main_subject_id: str | None = None,
        scenario_scope: ScenarioScope | str = ScenarioScope.ALL_APPLICABLE,
        enable_special_fund_context: bool = True,
        enhancement_options: dict | None = None,
        compatibility_source: str | None = None,
    ) -> AnalysisContext:
        return AnalysisContext(
            project_id=project_id,
            analysis_mode=AnalysisMode(analysis_mode),
            main_subject_id=main_subject_id,
            scenario_scope=ScenarioScope(scenario_scope),
            enable_special_fund_context=bool(enable_special_fund_context),
            enhancement_options=enhancement_options or {},
            compatibility_source=compatibility_source,
        )

    def preview(self, context: AnalysisContext) -> dict:
        return analysis_preview_service.preview(context)

    def run(
        self,
        context: AnalysisContext,
        *,
        risk_params: dict | None = None,
        analysis_job_id: str | None = None,
    ) -> dict:
        started_at = perf_counter()
        resolved_params = {**DEFAULT_RISK_PARAMS, **(risk_params or {})}
        preview = self.preview(context)
        if context.analysis_mode == AnalysisMode.SUBJECT_PROFILE_ENHANCED:
            if not preview["mode_available"]:
                raise ValueError(preview["mode_unavailable_reason"])
            if not context.main_subject_id:
                raise ValueError("主体身份与职权增强分析必须选择主要对象")
            if not preview["main_subject_profile_complete"]:
                raise ValueError("主体画像不完整：" + "；".join(preview["missing_profile_fields"]))

        versions = dict(preview["config_versions"])
        versions["risk_params_sha256"] = self._stable_hash(resolved_params)
        snapshot = analysis_config_service.create_snapshot(
            context,
            risk_params=resolved_params,
            feature_flags=preview["feature_flags"],
            config_versions=versions,
            analysis_job_id=analysis_job_id,
        )
        write_operation_log(
            project_id=context.project_id,
            user_id=None,
            action_type="ANALYSIS_MODE_SELECTED",
            target_type="analysis_config_snapshot",
            target_id=snapshot["id"],
            detail={
                "analysis_mode": context.analysis_mode.value,
                "scenario_scope": context.scenario_scope.value,
                "main_subject_id": context.main_subject_id,
                "compatibility_source": context.compatibility_source,
            },
        )
        default_started = perf_counter()
        try:
            result = risk_service.run_rules(context.project_id, resolved_params)
        except Exception as exc:
            analysis_config_service.fail_snapshot(
                context.project_id, snapshot["id"], stage="DEFAULT_ANALYSIS", error=exc,
            )
            raise
        default_duration = perf_counter() - default_started
        adapter_enabled = bool(preview["feature_flags"].get("enable_legacy_special_fund_adapter"))
        auto_activation = bool(preview["feature_flags"].get("enable_special_fund_auto_activation"))
        special_scope = context.scenario_scope == ScenarioScope.SPECIAL_FUND_ONLY
        should_run_adapter = (
            context.enable_special_fund_context
            and preview["special_fund_context_available"]
            and adapter_enabled
            and (auto_activation or special_scope or context.analysis_mode == AnalysisMode.SUBJECT_PROFILE_ENHANCED)
        )
        anomalies = []
        special_fund_duration = 0.0
        if should_run_adapter:
            from app.services.legacy_special_fund_adapter import legacy_special_fund_adapter
            write_operation_log(
                project_id=context.project_id,
                user_id=None,
                action_type="LEGACY_SPECIAL_FUND_ANALYSIS_CALLED",
                target_type="analysis_config_snapshot",
                target_id=snapshot["id"],
                detail={
                    "legacy_algorithm_version": "embedded-public-fund-v1",
                    "scenario_scope": context.scenario_scope.value,
                },
            )
            adapter_started = perf_counter()
            try:
                anomalies = legacy_special_fund_adapter.run(context, snapshot["id"])
            except Exception as exc:
                analysis_config_service.fail_snapshot(
                    context.project_id, snapshot["id"], stage="SPECIAL_FUND_ANALYSIS", error=exc,
                )
                raise
            special_fund_duration = perf_counter() - adapter_started
        enhancement = {"clue_count": 0, "scenario_ids": [], "clues": [], "status": "NOT_APPLICABLE", "reason": ""}
        enhancement_duration = 0.0
        if context.analysis_mode == AnalysisMode.SUBJECT_PROFILE_ENHANCED:
            from app.services.profile_enhancement_service import profile_enhancement_service
            write_operation_log(
                project_id=context.project_id, user_id=None, action_type="ENHANCED_SCAN_STARTED",
                target_type="analysis_config_snapshot", target_id=snapshot["id"],
                detail={"main_subject_id": context.main_subject_id, "graph_depth": preview["graph_depth"]},
            )
            enhancement_started = perf_counter()
            try:
                enhancement = profile_enhancement_service.run(context, snapshot["id"])
            except Exception as exc:
                analysis_config_service.fail_snapshot(
                    context.project_id, snapshot["id"], stage="PROFILE_ENHANCEMENT", error=exc,
                )
                raise
            enhancement_duration = perf_counter() - enhancement_started
            write_operation_log(
                project_id=context.project_id, user_id=None, action_type="ENHANCED_SCAN_COMPLETED",
                target_type="analysis_config_snapshot", target_id=snapshot["id"],
                detail={"main_subject_id": context.main_subject_id, "clue_count": enhancement["clue_count"], "status": enhancement["status"]},
            )
        total_duration = perf_counter() - started_at
        durations = {
            "default_analysis_duration": round(default_duration, 6),
            "special_fund_duration": round(special_fund_duration, 6),
            "profile_enhancement_duration": round(enhancement_duration, 6),
            "graph_trace_duration": float((enhancement.get("durations") or {}).get("graph_trace_duration") or 0),
            "result_merge_duration": float((enhancement.get("durations") or {}).get("result_merge_duration") or 0),
            "total_duration": round(total_duration, 6),
        }
        response = {
            **result,
            "analysis_mode": context.analysis_mode.value,
            "enhancement_applied": context.analysis_mode == AnalysisMode.SUBJECT_PROFILE_ENHANCED,
            "main_subject_id": context.main_subject_id,
            "enhanced_scenarios": enhancement["scenario_ids"],
            "profile_version": (enhancement.get("profile") or {}).get("profile_version"),
            "analysis_config_snapshot_id": snapshot["id"],
            "special_fund_adapter_applied": should_run_adapter,
            "special_fund_anomalies_count": len(anomalies),
            "special_fund_anomaly_ids": [item.id for item in anomalies],
            "special_fund_context_status": preview["special_fund_context_status"],
            "enhanced_clues_count": enhancement["clue_count"],
            "enhanced_clue_ids": [item.id for item in enhancement["clues"]],
            "enhanced_scan_status": enhancement["status"],
            "enhanced_scan_reason": enhancement["reason"],
            "scenario_assessments": preview.get("scenario_assessments", []),
            "durations": durations,
        }
        analysis_config_service.complete_snapshot(
            context.project_id,
            snapshot["id"],
            result_summary={
                "risk_count": result.get("risk_count", 0),
                "special_fund_anomalies_count": len(anomalies),
                "enhanced_clues_count": enhancement["clue_count"],
                "enhanced_scan_status": enhancement["status"],
                "scenario_assessments": preview.get("scenario_assessments", []),
            },
            durations=durations,
        )
        return response

    @staticmethod
    def _stable_hash(value: dict) -> str:
        canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


analysis_orchestrator = AnalysisOrchestrator()
