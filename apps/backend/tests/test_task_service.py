from app.core.config import settings
from app.db.sqlite import run_sqlite_migrations
from app.services.task_service import task_service


def test_batch_task_can_be_cancelled_and_keeps_retry_context(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    task_id = task_service.start(
        "project-1",
        "batch_parse",
        "正在解析",
        {"source_file_ids": ["file-1", "file-2"], "reparse_processed": False},
    )

    cancelled = task_service.cancel(task_id)

    assert cancelled is not None
    assert cancelled["status"] == "cancelled"
    assert task_service.is_cancelled(task_id)
    assert "file-1" in cancelled["detail_json"]


def test_completed_task_cannot_be_cancelled(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    task_id = task_service.start("project-1", "report_pdf", "正在生成")
    task_service.finish(task_id, "已完成")

    task = task_service.cancel(task_id)

    assert task is not None
    assert task["status"] == "completed"


def test_task_list_limit_avoids_loading_unneeded_history(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    run_sqlite_migrations()
    for index in range(5):
        task_service.start("project-1", "analysis_refresh", f"任务{index}")

    assert len(task_service.list("project-1", limit=2)) == 2
