from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.db.sqlite import run_sqlite_migrations
from app.services.project_service import project_service


def _payload(code: str) -> SimpleNamespace:
    return SimpleNamespace(
        project_name="项目编号复用测试",
        project_code=code,
        description=None,
        investigation_start_date=None,
        investigation_end_date=None,
    )


def test_deleted_project_code_can_be_reused(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()

    deleted_project = project_service.create_project(_payload("CASE-REUSE-001"))
    assert project_service.delete_project(deleted_project["id"])

    replacement = project_service.create_project(_payload("CASE-REUSE-001"))
    assert replacement["project_code"] == "CASE-REUSE-001"
    assert replacement["id"] != deleted_project["id"]
