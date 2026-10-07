from uuid import uuid4

from app.db.sqlite import get_sqlite_connection, rows_to_dicts

class TagService:
    def list_tags(self, project_id: str, target_type: str | None = None) -> list[dict]:
        with get_sqlite_connection() as conn:
            if target_type:
                rows = conn.execute("SELECT * FROM manual_tags WHERE project_id = ? AND target_type = ? ORDER BY created_at DESC", (project_id, target_type)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM manual_tags WHERE project_id = ? ORDER BY created_at DESC", (project_id,)).fetchall()
        return rows_to_dicts(rows)

    def add_tag(self, project_id: str, payload: dict) -> dict:
        with get_sqlite_connection() as conn:
            tag_id = str(uuid4())
            conn.execute("INSERT INTO manual_tags (id, project_id, target_type, target_key, tag_name, color, note) VALUES (?, ?, ?, ?, ?, ?, ?)", (tag_id, project_id, payload["target_type"], payload["target_key"], payload["tag_name"], payload.get("color"), payload.get("note")))
            row = conn.execute("SELECT * FROM manual_tags WHERE id = ?", (tag_id,)).fetchone()
        return dict(row)

    def delete_tag(self, project_id: str, tag_id: str) -> None:
        with get_sqlite_connection() as conn:
            conn.execute("DELETE FROM manual_tags WHERE id = ? AND project_id = ?", (tag_id, project_id))

tag_service = TagService()
