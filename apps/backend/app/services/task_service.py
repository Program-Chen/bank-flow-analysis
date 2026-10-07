import json
from uuid import uuid4
from app.db.sqlite import get_sqlite_connection, rows_to_dicts

class TaskService:
    def start(self, project_id: str | None, task_type: str, message: str = "任务开始", detail: dict | None = None) -> str:
        task_id = str(uuid4())
        with get_sqlite_connection() as conn:
            conn.execute("INSERT INTO background_tasks (id, project_id, task_type, status, progress, message, detail_json) VALUES (?, ?, ?, 'running', 0, ?, ?)", (task_id, project_id, task_type, message, json.dumps(detail or {}, ensure_ascii=False)))
        return task_id
    def finish(self, task_id: str, message: str, detail: dict | None = None) -> None:
        with get_sqlite_connection() as conn:
            conn.execute("UPDATE background_tasks SET status='completed', progress=100, message=?, detail_json=?, finished_at=CURRENT_TIMESTAMP WHERE id=? AND status='running'", (message, json.dumps(detail or {}, ensure_ascii=False), task_id))
    def update(self, task_id: str, progress: int, message: str) -> None:
        with get_sqlite_connection() as conn:
            conn.execute(
                "UPDATE background_tasks SET progress=?, message=? WHERE id=? AND status='running'",
                (max(0, min(progress, 99)), message, task_id),
            )
    def fail(self, task_id: str, message: str) -> None:
        with get_sqlite_connection() as conn:
            conn.execute("UPDATE background_tasks SET status='failed', message=?, finished_at=CURRENT_TIMESTAMP WHERE id=? AND status='running'", (message, task_id))
    def get(self, task_id: str) -> dict | None:
        with get_sqlite_connection() as conn:
            row = conn.execute("SELECT * FROM background_tasks WHERE id=?", (task_id,)).fetchone()
        return dict(row) if row else None
    def is_cancelled(self, task_id: str) -> bool:
        task = self.get(task_id)
        return bool(task and task["status"] == "cancelled")
    def cancel(self, task_id: str) -> dict | None:
        with get_sqlite_connection() as conn:
            row = conn.execute("SELECT * FROM background_tasks WHERE id=?", (task_id,)).fetchone()
            if not row: return None
            if row["task_type"] != "batch_parse" or row["status"] != "running": return dict(row)
            conn.execute("UPDATE background_tasks SET status='cancelled', message='已取消，已入库数据保留', finished_at=CURRENT_TIMESTAMP WHERE id=?", (task_id,))
        return self.get(task_id)
    def list(self, project_id: str | None = None, limit: int = 50) -> list[dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                "SELECT * FROM background_tasks WHERE (? IS NULL OR project_id = ?) ORDER BY created_at DESC LIMIT ?",
                (project_id, project_id, max(1, min(int(limit), 200))),
            ).fetchall()
        return rows_to_dicts(rows)
task_service = TaskService()
