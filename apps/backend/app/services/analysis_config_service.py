import json
from uuid import uuid4

from app.db.sqlite import get_sqlite_connection
from app.models.analysis import AnalysisContext


class AnalysisConfigService:
    def create_snapshot(
        self,
        context: AnalysisContext,
        *,
        risk_params: dict,
        feature_flags: dict,
        config_versions: dict,
        analysis_job_id: str | None = None,
        created_by: str | None = None,
    ) -> dict:
        snapshot_id = str(uuid4())
        with get_sqlite_connection() as conn:
            conn.execute(
                """
                INSERT INTO analysis_config_snapshots (
                    id, project_id, analysis_job_id, analysis_mode, main_subject_id,
                    scenario_scope, enable_special_fund_context,
                    enhancement_options_json, feature_flags_json, risk_params_json,
                    config_versions_json, compatibility_source, created_by
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot_id,
                    context.project_id,
                    analysis_job_id,
                    context.analysis_mode.value,
                    context.main_subject_id,
                    context.scenario_scope.value,
                    int(context.enable_special_fund_context),
                    json.dumps(context.enhancement_options, ensure_ascii=False, sort_keys=True),
                    json.dumps(feature_flags, ensure_ascii=False, sort_keys=True),
                    json.dumps(risk_params, ensure_ascii=False, sort_keys=True),
                    json.dumps(config_versions, ensure_ascii=False, sort_keys=True),
                    context.compatibility_source,
                    created_by,
                ),
            )
        return self.get_snapshot(context.project_id, snapshot_id)

    def get_snapshot(self, project_id: str, snapshot_id: str) -> dict | None:
        with get_sqlite_connection() as conn:
            row = conn.execute(
                "SELECT * FROM analysis_config_snapshots WHERE project_id = ? AND id = ?",
                (project_id, snapshot_id),
            ).fetchone()
        return self._deserialize(dict(row)) if row else None

    def list_snapshots(self, project_id: str, limit: int = 50) -> list[dict]:
        safe_limit = min(max(int(limit), 1), 200)
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM analysis_config_snapshots
                WHERE project_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (project_id, safe_limit),
            ).fetchall()
        return [self._deserialize(dict(row)) for row in rows]

    def latest_completed_snapshot_id(self, project_id: str) -> str | None:
        with get_sqlite_connection() as conn:
            row = conn.execute(
                """SELECT id FROM analysis_config_snapshots
                   WHERE project_id = ? AND run_status = 'COMPLETED'
                   ORDER BY completed_at DESC, created_at DESC, id DESC
                   LIMIT 1""",
                (project_id,),
            ).fetchone()
        return str(row["id"]) if row else None

    def complete_snapshot(
        self,
        project_id: str,
        snapshot_id: str,
        *,
        result_summary: dict,
        durations: dict,
    ) -> dict:
        with get_sqlite_connection() as conn:
            conn.execute(
                """
                UPDATE analysis_config_snapshots
                SET run_status = 'COMPLETED', result_summary_json = ?, durations_json = ?,
                    completed_at = CURRENT_TIMESTAMP
                WHERE project_id = ? AND id = ?
                """,
                (
                    json.dumps(result_summary, ensure_ascii=False, sort_keys=True),
                    json.dumps(durations, ensure_ascii=False, sort_keys=True),
                    project_id,
                    snapshot_id,
                ),
            )
        return self.get_snapshot(project_id, snapshot_id)

    def fail_snapshot(self, project_id: str, snapshot_id: str, *, stage: str, error: Exception) -> dict:
        # 只记录失败阶段和异常类型，避免把账号、姓名或原始数据写入任务日志。
        summary = {"failed_stage": stage, "error_type": type(error).__name__}
        with get_sqlite_connection() as conn:
            conn.execute(
                """
                UPDATE analysis_config_snapshots
                SET run_status = 'FAILED', result_summary_json = ?, completed_at = CURRENT_TIMESTAMP
                WHERE project_id = ? AND id = ?
                """,
                (json.dumps(summary, ensure_ascii=False, sort_keys=True), project_id, snapshot_id),
            )
        return self.get_snapshot(project_id, snapshot_id)

    @staticmethod
    def _deserialize(item: dict) -> dict:
        for source, target in (
            ("enhancement_options_json", "enhancement_options"),
            ("feature_flags_json", "feature_flags"),
            ("risk_params_json", "risk_params"),
            ("config_versions_json", "config_versions"),
            ("result_summary_json", "result_summary"),
            ("durations_json", "durations"),
        ):
            raw_value = item.pop(source, None)
            try:
                parsed = json.loads(raw_value) if isinstance(raw_value, str) and raw_value else raw_value
            except (json.JSONDecodeError, TypeError):
                parsed = None
            item[target] = parsed if isinstance(parsed, dict) else {}
        item["enable_special_fund_context"] = bool(item.get("enable_special_fund_context"))
        return item


analysis_config_service = AnalysisConfigService()
