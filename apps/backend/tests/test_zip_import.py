from pathlib import Path
import zipfile

from app.core.config import settings
from app.db.sqlite import get_sqlite_connection, run_sqlite_migrations
from app.services.import_service import import_service


def test_zip_import_registers_supported_members_and_preserves_archive(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    project_id = "zip-project"
    with get_sqlite_connection() as conn:
        conn.execute(
            "INSERT INTO projects (id, project_name, project_code) VALUES (?, ?, ?)",
            (project_id, "压缩包导入测试", "ZIP-001"),
        )

    archive_path = tmp_path / "materials.zip"
    with zipfile.ZipFile(archive_path, "w") as package:
        package.writestr("银行流水/流水.xlsx", b"xlsx-placeholder")
        package.writestr("银行流水/明细.csv", "date,amount\n2026-01-01,100\n")
        package.writestr("__MACOSX/._流水.xlsx", b"metadata")
        package.writestr("说明.txt", "ignored")

    result = import_service.register_zip(
        project_id=project_id, temp_path=archive_path, original_filename="materials.zip"
    )

    assert result["archive"]["import_status"] == "archive_extracted"
    assert len(result["files"]) == 2
    assert {item["file_type"] for item in result["files"]} == {"xlsx", "csv"}
    assert len(result["skipped"]) == 2
    assert all(Path(item["stored_path"]).exists() for item in [result["archive"], *result["files"]])


def test_zip_import_rejects_encrypted_member_metadata() -> None:
    member = zipfile.ZipInfo("secret.xlsx")
    member.flag_bits = 0x1
    try:
        import_service._validate_zip_members([member])
    except ValueError as exc:
        assert "加密压缩包" in str(exc)
    else:
        raise AssertionError("加密压缩包应被拒绝")
