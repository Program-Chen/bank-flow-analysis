from threading import Lock

from app.db.sqlite import get_sqlite_connection
from app.services.log_service import write_operation_log


class AnalysisRefreshService:
    def __init__(self) -> None:
        self._locks: dict[str, Lock] = {}

    def mark_changed(self, project_id: str, reason: str) -> int:
        with get_sqlite_connection() as conn:
            conn.execute(
                """INSERT INTO project_analysis_state(project_id,data_version,analyzed_version,status,last_reason)
                   VALUES (?,1,0,'stale',?)
                   ON CONFLICT(project_id) DO UPDATE SET
                     data_version=data_version+1,status='stale',last_reason=excluded.last_reason,
                     last_error_code=NULL,last_error_message=NULL,updated_at=CURRENT_TIMESTAMP""",
                (project_id, reason),
            )
            return int(conn.execute("SELECT data_version FROM project_analysis_state WHERE project_id=?", (project_id,)).fetchone()[0])

    def queue_refresh(self, project_id: str) -> dict:
        with get_sqlite_connection() as conn:
            row = conn.execute(
                "SELECT status, data_version FROM project_analysis_state WHERE project_id=?", (project_id,)
            ).fetchone()
            if row and row["status"] in {"queued", "running"}:
                return {"status": row["status"], "data_version": int(row["data_version"])}
            conn.execute(
                """INSERT INTO project_analysis_state(project_id,data_version,analyzed_version,status)
                   VALUES (?,0,0,'queued')
                   ON CONFLICT(project_id) DO UPDATE SET
                     status='queued',last_error_code=NULL,last_error_message=NULL,updated_at=CURRENT_TIMESTAMP""",
                (project_id,),
            )
            version = conn.execute(
                "SELECT data_version FROM project_analysis_state WHERE project_id=?", (project_id,)
            ).fetchone()[0]
        return {"status": "queued", "data_version": int(version)}

    def refresh(self, project_id: str) -> dict:
        lock = self._locks.setdefault(project_id, Lock())
        if not lock.acquire(blocking=False):
            return {"status": "already_running"}
        try:
            from app.services.analysis_orchestrator import analysis_orchestrator
            from app.services.analysis_config_service import analysis_config_service
            refresh_cycles = 0
            while True:
                refresh_cycles += 1
                with get_sqlite_connection() as conn:
                    row = conn.execute(
                        "SELECT data_version FROM project_analysis_state WHERE project_id=?", (project_id,),
                    ).fetchone()
                    target_version = int(row["data_version"]) if row else 0
                    conn.execute(
                        """UPDATE project_analysis_state
                           SET status='running',last_error_code=NULL,last_error_message=NULL,
                               refresh_started_at=CURRENT_TIMESTAMP,updated_at=CURRENT_TIMESTAMP
                           WHERE project_id=?""",
                        (project_id,),
                    )
                previous_snapshot_id = analysis_config_service.latest_completed_snapshot_id(project_id)
                previous_snapshot = (
                    analysis_config_service.get_snapshot(project_id, previous_snapshot_id)
                    if previous_snapshot_id else None
                )
                context = analysis_orchestrator.build_context(
                    project_id,
                    analysis_mode=(previous_snapshot or {}).get("analysis_mode", "DEFAULT_ANALYSIS"),
                    main_subject_id=(previous_snapshot or {}).get("main_subject_id"),
                    scenario_scope=(previous_snapshot or {}).get("scenario_scope", "ALL_APPLICABLE"),
                    enable_special_fund_context=(previous_snapshot or {}).get("enable_special_fund_context", True),
                    enhancement_options=(previous_snapshot or {}).get("enhancement_options") or {},
                    compatibility_source="AUTO_REFRESH_ANALYSIS",
                )
                inherited_risk_params = (previous_snapshot or {}).get("risk_params") or None
                result = analysis_orchestrator.run(context, risk_params=inherited_risk_params)
                with get_sqlite_connection() as conn:
                    current = conn.execute(
                        "SELECT data_version FROM project_analysis_state WHERE project_id=?", (project_id,),
                    ).fetchone()
                    current_version = int(current["data_version"]) if current else target_version
                    status = "current" if current_version == target_version else "stale"
                    conn.execute(
                        """UPDATE project_analysis_state
                           SET analyzed_version=?,status=?,analyzed_at=CURRENT_TIMESTAMP,
                               last_error_code=NULL,last_error_message=NULL,updated_at=CURRENT_TIMESTAMP
                           WHERE project_id=?""",
                        (target_version, status, project_id),
                    )
                write_operation_log(
                    project_id=project_id, user_id=None, action_type="AUTO_REFRESH_ANALYSIS",
                    target_type="project", target_id=project_id,
                    detail={
                        "data_version": target_version,
                        "risk_count": result.get("risk_count", 0),
                        "inherited_snapshot_id": previous_snapshot_id,
                        "analysis_mode": context.analysis_mode.value,
                        "main_subject_id": context.main_subject_id,
                        "scenario_scope": context.scenario_scope.value,
                        "refresh_cycle": refresh_cycles,
                    },
                )
                if status == "current":
                    return {
                        "status": status,
                        "data_version": target_version,
                        "inherited_snapshot_id": previous_snapshot_id,
                        "refresh_cycles": refresh_cycles,
                        **result,
                    }
        except Exception as exc:
            error_code = type(exc).__name__
            error_message = "自动更新未完成，上一版分析结果已保留。可以直接重试；如再次失败，请查看后台任务。"
            with get_sqlite_connection() as conn:
                conn.execute(
                    """UPDATE project_analysis_state
                       SET status='failed',last_error_code=?,last_error_message=?,updated_at=CURRENT_TIMESTAMP
                       WHERE project_id=?""",
                    (error_code, error_message, project_id),
                )
            raise
        finally:
            lock.release()

    def get_state(self, project_id: str) -> dict:
        with get_sqlite_connection() as conn:
            row = conn.execute("SELECT * FROM project_analysis_state WHERE project_id=?", (project_id,)).fetchone()
        return dict(row) if row else {"project_id":project_id,"data_version":0,"analyzed_version":0,"status":"current"}


analysis_refresh_service = AnalysisRefreshService()
