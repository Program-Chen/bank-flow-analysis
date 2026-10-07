from pathlib import Path

from app.core.config import settings
from app.db.init_db import repair_moved_source_file_paths
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations


def test_repair_moved_source_file_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    project_id = "p1"
    raw_dir = settings.raw_files_dir / project_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    evidence = raw_dir / "evidence.xlsx"
    evidence.write_bytes(b"test")

    with get_sqlite_connection() as conn:
        conn.execute("INSERT INTO projects (id, project_name, project_code) VALUES (?, ?, ?)", (project_id, "测试项目", "TEST"))
        conn.execute(
            """INSERT INTO source_files
               (id, project_id, original_filename, stored_path, file_type, file_sha256, file_size)
               VALUES ('f1', ?, 'evidence.xlsx', '/old/mac/path/evidence.xlsx', 'xlsx', 'hash', 4)""",
            (project_id,),
        )

    repair_moved_source_file_paths()

    with get_sqlite_connection() as conn:
        stored_path = conn.execute("SELECT stored_path FROM source_files WHERE id = 'f1'").fetchone()[0]
    assert Path(stored_path) == evidence.resolve()
