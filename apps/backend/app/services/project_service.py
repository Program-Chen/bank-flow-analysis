import uuid
import sqlite3
from typing import TYPE_CHECKING

from app.db.sqlite import get_sqlite_connection, rows_to_dicts
from app.db.duckdb import get_duckdb_connection
from app.services.log_service import write_operation_log

if TYPE_CHECKING:
    from app.schemas.project import ProjectCreate, ProjectUpdate


class ProjectService:
    @staticmethod
    def _archived_project_code(project_code: str, project_id: str) -> str:
        """逻辑删除仍保留项目记录，但必须释放用户可见的项目编号。"""
        return f"{project_code}__deleted__{project_id[:8]}"

    def list_projects(self) -> list[dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """
                SELECT p.*,
                       (SELECT COUNT(*) FROM source_files sf
                        WHERE sf.project_id = p.id AND sf.import_status != 'deleted') AS source_file_count,
                       (SELECT COUNT(*) FROM review_tasks rt
                        WHERE rt.project_id = p.id AND rt.status = 'pending') AS pending_review_count,
                       COALESCE(
                         (SELECT MAX(ol.created_at) FROM operation_logs ol WHERE ol.project_id = p.id),
                         p.updated_at,
                         p.created_at
                       ) AS last_activity_at
                FROM projects p
                WHERE p.status != 'deleted'
                ORDER BY last_activity_at DESC, p.created_at DESC
                """
            ).fetchall()
        projects = rows_to_dicts(rows)
        if not projects:
            return projects

        project_ids = [item["id"] for item in projects]
        placeholders = ", ".join("?" for _ in project_ids)
        with get_duckdb_connection() as conn:
            transaction_rows = conn.execute(
                f"SELECT project_id, COUNT(*) FROM transactions WHERE project_id IN ({placeholders}) GROUP BY project_id",
                project_ids,
            ).fetchall()
            risk_rows = conn.execute(
                f"""SELECT project_id, COUNT(*) FROM risk_clues
                    WHERE project_id IN ({placeholders}) AND COALESCE(review_status, 'pending') != 'excluded'
                    GROUP BY project_id""",
                project_ids,
            ).fetchall()
        transaction_counts = dict(transaction_rows)
        risk_counts = dict(risk_rows)
        for item in projects:
            item["transaction_count"] = int(transaction_counts.get(item["id"], 0))
            item["risk_clue_count"] = int(risk_counts.get(item["id"], 0))
        return projects

    def create_project(self, payload: "ProjectCreate") -> dict:
        project_id = str(uuid.uuid4())
        try:
            with get_sqlite_connection() as conn:
                # 兼容旧版本已逻辑删除、但仍占用项目编号的记录。
                archived_rows = conn.execute(
                    "SELECT id FROM projects WHERE project_code = ? AND status = 'deleted'",
                    (payload.project_code,),
                ).fetchall()
                for archived in archived_rows:
                    conn.execute(
                        "UPDATE projects SET project_code = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                        (
                            self._archived_project_code(payload.project_code, archived["id"]),
                            archived["id"],
                        ),
                    )
                conn.execute(
                    """
                    INSERT INTO projects
                    (id, project_name, project_code, description, investigation_start_date, investigation_end_date)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        project_id,
                        payload.project_name,
                        payload.project_code,
                        payload.description,
                        payload.investigation_start_date,
                        payload.investigation_end_date,
                    ),
                )
                row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        except sqlite3.IntegrityError as exc:
            raise ValueError("项目编号已存在，请换一个项目编号") from exc
        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="create_project",
            target_type="project",
            target_id=project_id,
            detail={"project_name": payload.project_name, "project_code": payload.project_code},
        )
        return dict(row)

    def update_project(self, project_id: str, payload: "ProjectUpdate") -> dict | None:
        current = self.get_project(project_id)
        if not current:
            return None

        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            return current

        assignments = [f"{key} = ?" for key in updates]
        values = list(updates.values())
        assignments.append("updated_at = CURRENT_TIMESTAMP")
        values.append(project_id)

        with get_sqlite_connection() as conn:
            conn.execute(
                f"UPDATE projects SET {', '.join(assignments)} WHERE id = ?",
                tuple(values),
            )
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="update_project",
            target_type="project",
            target_id=project_id,
            detail=updates,
        )
        return dict(row)

    def get_project(self, project_id: str) -> dict | None:
        with get_sqlite_connection() as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE id = ? AND status != 'deleted'",
                (project_id,),
            ).fetchone()
        return dict(row) if row else None

    def delete_project(self, project_id: str) -> bool:
        current = self.get_project(project_id)
        if not current:
            return False

        with get_sqlite_connection() as conn:
            conn.execute(
                """
                UPDATE projects
                SET status = 'deleted', project_code = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (self._archived_project_code(current["project_code"], project_id), project_id),
            )
        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="delete_project",
            target_type="project",
            target_id=project_id,
            detail={"project_name": current["project_name"], "project_code": current["project_code"]},
        )
        return True


project_service = ProjectService()
