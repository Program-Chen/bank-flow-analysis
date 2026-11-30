import sys

from app.core.config import settings
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.import_service import import_service


def _register_source_file(project_id: str, source_file_id: str, stored_path: str) -> None:
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, ?, ?)",
            (project_id, "原件打开测试", "OPEN-001"),
        )
        conn.execute(
            """INSERT INTO source_files
               (id, project_id, original_filename, stored_path, file_type, file_sha256, file_size, import_status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (source_file_id, project_id, "银行流水.xlsx", stored_path, "xlsx", "hash", 4, "parsed"),
        )


def test_open_original_file_uses_registered_read_only_copy(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    original = settings.raw_files_dir / "p1" / "source.xlsx"
    original.parent.mkdir(parents=True)
    original.write_bytes(b"test")
    _register_source_file("p1", "f1", str(original))
    launched = []
    if sys.platform == "win32":
        monkeypatch.setattr("app.services.import_service.os.startfile", launched.append)
    else:
        monkeypatch.setattr(
            "app.services.import_service.subprocess.Popen",
            lambda args, **kwargs: launched.append(args[-1]),
        )

    result = import_service.open_original_file("p1", "f1")

    assert result == {"opened": True, "original_filename": "银行流水.xlsx"}
    assert launched == [str(original.resolve())]


def test_open_original_file_rejects_path_outside_raw_storage(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    outside = tmp_path / "outside.xlsx"
    outside.write_bytes(b"test")
    _register_source_file("p2", "f2", str(outside))

    try:
        import_service.open_original_file("p2", "f2")
    except ValueError as exc:
        assert "受控存储目录" in str(exc)
    else:
        raise AssertionError("受控目录之外的文件不应被打开")
