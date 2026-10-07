import json
import os
import platform
import subprocess
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.services.project_service import project_service
from app.services.report_service import report_service
from app.services.task_service import task_service
from app.db.sqlite import get_sqlite_connection
from app.core.config import settings
from app.services.log_service import write_operation_log

router = APIRouter(prefix="/projects/{project_id}/reports", tags=["reports"])
REPORT_TYPES = {
    "综合报告", "主体增强综合报告", "账户画像", "人员资金画像", "交易对手",
    "风险线索", "重点交易明细", "数据完整率", "时间分析",
}


def _validate_report_type(report_type: str) -> None:
    if report_type not in REPORT_TYPES:
        raise HTTPException(status_code=400, detail="报告类型不支持")


@router.get("")
def report_history(project_id: str) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    with get_sqlite_connection() as conn:
        rows = conn.execute(
            """SELECT id, detail_json, created_at FROM operation_logs
               WHERE project_id = ? AND action_type = 'EXPORT_REPORT'
               ORDER BY created_at DESC LIMIT 100""", (project_id,)
        ).fetchall()
    return [{"id": row["id"], "created_at": row["created_at"], **json.loads(row["detail_json"] or "{}")} for row in rows]


@router.post("/open")
def open_report(project_id: str, filename: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if not filename or Path(filename).name != filename:
        raise HTTPException(status_code=400, detail="报告文件名无效")
    path = (settings.exports_dir / filename).resolve()
    if path.parent != settings.exports_dir.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="报告文件不存在，可能已被移动或删除")
    try:
        if platform.system() == "Darwin":
            subprocess.Popen(["open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif platform.system() == "Windows":
            os.startfile(str(path))
        else:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"无法打开报告：{exc}") from exc
    write_operation_log(project_id=project_id, user_id=None, action_type="OPEN_REPORT", target_type="project_report", target_id=project_id, detail={"filename": filename})
    return {"opened": True, "filename": filename}


@router.get("/excel")
def export_excel(project_id: str, report_type: str = "综合报告") -> FileResponse:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    _validate_report_type(report_type)
    task_id = task_service.start(project_id, "report_excel", "正在生成Excel报告")
    try:
        file_path = report_service.export_excel(project_id, report_type)
        task_service.finish(task_id, "Excel报告生成完成", {"filename": file_path.name})
    except (OSError, RuntimeError, ValueError) as exc:
        task_service.fail(task_id, "Excel报告生成失败")
        raise HTTPException(status_code=500, detail=f"报告生成失败：{exc}") from exc
    return FileResponse(
        path=file_path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=file_path.name,
    )

@router.get("/word")
def export_word(project_id: str, report_type: str = "综合报告") -> FileResponse:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    _validate_report_type(report_type)
    task_id = task_service.start(project_id, "report_word", "正在生成Word报告")
    try:
        path = report_service.export_docx(project_id, report_type)
        task_service.finish(task_id, "Word报告生成完成", {"filename": path.name})
    except (OSError, RuntimeError, ValueError) as exc:
        task_service.fail(task_id, "Word报告生成失败")
        raise HTTPException(status_code=500, detail=f"报告生成失败：{exc}") from exc
    return FileResponse(path=path, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", filename=path.name)

@router.get("/pdf")
def export_pdf(project_id: str, report_type: str = "综合报告") -> FileResponse:
    if not project_service.get_project(project_id): raise HTTPException(status_code=404, detail="项目不存在")
    _validate_report_type(report_type)
    task_id = task_service.start(project_id, "report_pdf", "正在生成PDF报告")
    try:
        path = report_service.export_pdf(project_id, report_type)
        task_service.finish(task_id, "PDF报告生成完成", {"filename": path.name})
    except (OSError, RuntimeError, ValueError) as exc:
        task_service.fail(task_id, "PDF报告生成失败")
        raise HTTPException(status_code=500, detail=f"报告生成失败：{exc}") from exc
    return FileResponse(path=path, media_type="application/pdf", filename=path.name)
