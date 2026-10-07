import json
from uuid import uuid4

from app.db.sqlite import get_sqlite_connection
from app.services.log_service import write_operation_log


class AnalysisWorkspaceService:
    def list_filters(self, project_id: str, page_key: str = "statistics") -> list[dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM analysis_saved_filters WHERE project_id = ? AND page_key = ? ORDER BY updated_at DESC",
                (project_id, page_key),
            ).fetchall()
        return [dict(row) | {"filter": json.loads(row["filter_json"] or "{}")} for row in rows]

    def save_filter(self, project_id: str, page_key: str, name: str, payload: dict) -> dict:
        name = name.strip()
        if not name:
            raise ValueError("筛选方案名称不能为空")
        encoded = json.dumps(payload, ensure_ascii=False)
        with get_sqlite_connection() as conn:
            existing = conn.execute(
                "SELECT id FROM analysis_saved_filters WHERE project_id = ? AND page_key = ? AND filter_name = ?",
                (project_id, page_key, name),
            ).fetchone()
            if existing:
                filter_id = existing["id"]
                conn.execute(
                    "UPDATE analysis_saved_filters SET filter_json = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (encoded, filter_id),
                )
            else:
                filter_id = str(uuid4())
                conn.execute(
                    "INSERT INTO analysis_saved_filters (id, project_id, page_key, filter_name, filter_json) VALUES (?, ?, ?, ?, ?)",
                    (filter_id, project_id, page_key, name, encoded),
                )
        write_operation_log(project_id=project_id, user_id=None, action_type="save_analysis_filter", target_type="analysis_filter", target_id=filter_id, detail={"name": name, "page_key": page_key})
        return {"id": filter_id, "project_id": project_id, "page_key": page_key, "filter_name": name, "filter": payload}

    def delete_filter(self, project_id: str, filter_id: str) -> bool:
        with get_sqlite_connection() as conn:
            deleted = conn.execute(
                "DELETE FROM analysis_saved_filters WHERE id = ? AND project_id = ?",
                (filter_id, project_id),
            ).rowcount
        if deleted:
            write_operation_log(project_id=project_id, user_id=None, action_type="delete_analysis_filter", target_type="analysis_filter", target_id=filter_id, detail={})
        return bool(deleted)

    def list_snapshots(self, project_id: str, snapshot_type: str | None = None) -> list[dict]:
        params: list = [project_id]
        where = "project_id = ?"
        if snapshot_type:
            where += " AND snapshot_type = ?"
            params.append(snapshot_type)
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                f"SELECT * FROM analysis_snapshots WHERE {where} ORDER BY created_at DESC LIMIT 200",
                params,
            ).fetchall()
        return [dict(row) | {"scope": json.loads(row["scope_json"] or "{}"), "result": json.loads(row["result_json"] or "{}")} for row in rows]

    def save_snapshot(self, project_id: str, name: str, snapshot_type: str, scope: dict, result: dict) -> dict:
        if not name.strip():
            raise ValueError("快照名称不能为空")
        snapshot_id = str(uuid4())
        with get_sqlite_connection() as conn:
            conn.execute(
                "INSERT INTO analysis_snapshots (id, project_id, snapshot_name, snapshot_type, scope_json, result_json) VALUES (?, ?, ?, ?, ?, ?)",
                (snapshot_id, project_id, name.strip(), snapshot_type, json.dumps(scope, ensure_ascii=False, default=str), json.dumps(result, ensure_ascii=False, default=str)),
            )
        write_operation_log(project_id=project_id, user_id=None, action_type="save_analysis_snapshot", target_type="analysis_snapshot", target_id=snapshot_id, detail={"name": name, "snapshot_type": snapshot_type})
        return {"id": snapshot_id, "snapshot_name": name.strip(), "snapshot_type": snapshot_type, "scope": scope, "result": result}

    def delete_snapshot(self, project_id: str, snapshot_id: str) -> bool:
        with get_sqlite_connection() as conn:
            deleted = conn.execute(
                "DELETE FROM analysis_snapshots WHERE id = ? AND project_id = ?",
                (snapshot_id, project_id),
            ).rowcount
        if deleted:
            write_operation_log(project_id=project_id, user_id=None, action_type="delete_analysis_snapshot", target_type="analysis_snapshot", target_id=snapshot_id, detail={})
        return bool(deleted)


analysis_workspace_service = AnalysisWorkspaceService()
