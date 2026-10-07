from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, UploadFile

from app.schemas.source_file import ParseFileOut, SourceFileOut
from app.services.import_service import import_service
from app.services.project_service import project_service
from app.services.ocr_service import ocr_service
from pydantic import BaseModel

router = APIRouter(prefix="/projects/{project_id}/files", tags=["files"])


class ParseFileRequest(BaseModel):
    template_id: str | None = None


class BatchParseRequest(BaseModel):
    source_file_ids: list[str] | None = None
    reparse_processed: bool = False


class BatchDeleteRequest(BaseModel):
    source_file_ids: list[str]


@router.get("", response_model=list[SourceFileOut])
def list_files(project_id: str) -> list[dict]:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return import_service.list_files(project_id)


@router.post("", response_model=SourceFileOut)
async def upload_file(project_id: str, file: UploadFile = File(...)) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")

    suffix = Path(file.filename or "upload.bin").suffix
    with NamedTemporaryFile(delete=True, suffix=suffix) as temp:
        while chunk := await file.read(1024 * 1024):
            temp.write(chunk)
        temp.flush()
        return import_service.register_file(
            project_id=project_id,
            temp_path=Path(temp.name),
            original_filename=file.filename or "unknown",
        )


@router.post("/batch")
async def upload_files(project_id: str, files: list[UploadFile] = File(...)) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    if not files:
        raise HTTPException(status_code=400, detail="请选择至少一个文件")
    if len(files) > 100:
        raise HTTPException(status_code=400, detail="单次最多导入100个文件")
    results, errors = [], []
    archives, skipped = [], []
    for file in files:
        suffix = Path(file.filename or "upload.bin").suffix
        try:
            with NamedTemporaryFile(delete=True, suffix=suffix) as temp:
                while chunk := await file.read(1024 * 1024):
                    temp.write(chunk)
                temp.flush()
                filename = file.filename or "unknown"
                if Path(filename).suffix.lower() == ".zip":
                    extracted = import_service.register_zip(
                        project_id=project_id, temp_path=Path(temp.name), original_filename=filename
                    )
                    archives.append(extracted["archive"])
                    results.extend(extracted["files"])
                    errors.extend({"filename": f"{filename}/{item['filename']}", "error": item["error"]} for item in extracted["errors"])
                    skipped.extend({"filename": f"{filename}/{item['filename']}", "reason": item["reason"]} for item in extracted["skipped"])
                else:
                    results.append(import_service.register_file(project_id=project_id, temp_path=Path(temp.name), original_filename=filename))
        except Exception as exc:
            errors.append({"filename": file.filename or "unknown", "error": str(exc)})
    return {
        "total": len(files), "success_count": len(results),
        "duplicate_count": sum(1 for item in results if item.get("duplicate")),
        "failed_count": len(errors), "archive_count": len(archives),
        "skipped_count": len(skipped), "files": results, "archives": archives,
        "errors": errors, "skipped": skipped,
    }


@router.post("/{source_file_id}/parse", response_model=ParseFileOut)
def parse_file(project_id: str, source_file_id: str, background_tasks: BackgroundTasks, payload: ParseFileRequest | None = None) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        result = import_service.parse_registered_file(project_id=project_id, source_file_id=source_file_id, template_id=payload.template_id if payload else None)
        if result.get("transaction_count", 0):
            from app.services.analysis_refresh_service import analysis_refresh_service
            background_tasks.add_task(analysis_refresh_service.refresh, project_id)
        return result
    except ValueError as exc:
        import_service.record_parse_failure(source_file_id, str(exc))
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        import_service.record_parse_failure(source_file_id, str(exc))
        raise HTTPException(status_code=500, detail=f"解析失败：{exc}") from exc


@router.post("/batch-parse")
def batch_parse_files(project_id: str, payload: BatchParseRequest, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    from app.services.task_service import task_service
    task_id = task_service.start(project_id, "batch_parse", "正在准备批量识别银行流水", {"source_file_ids": payload.source_file_ids, "reparse_processed": payload.reparse_processed})
    background_tasks.add_task(
        import_service.batch_parse_files,
        project_id=project_id,
        source_file_ids=payload.source_file_ids,
        reparse_processed=payload.reparse_processed,
        task_id=task_id,
    )
    return {"task_id": task_id, "status": "running"}


@router.post("/batch-delete")
def batch_delete_files(project_id: str, payload: BatchDeleteRequest, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    source_file_ids = list(dict.fromkeys(payload.source_file_ids))
    if not source_file_ids:
        raise HTTPException(status_code=400, detail="请选择至少一份导入记录")
    if len(source_file_ids) > 100:
        raise HTTPException(status_code=400, detail="单次最多删除100份导入记录")

    deleted, failed = [], []
    transaction_count = 0
    risk_count = 0
    for source_file_id in source_file_ids:
        try:
            result = import_service.delete_registered_file(project_id=project_id, source_file_id=source_file_id)
            if result is None:
                failed.append({"source_file_id": source_file_id, "error": "导入记录不存在或已删除"})
                continue
            deleted.append(source_file_id)
            transaction_count += int(result.get("transaction_count", 0))
            risk_count += int(result.get("risk_count", 0))
        except Exception as exc:
            failed.append({"source_file_id": source_file_id, "error": str(exc)})

    if transaction_count:
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"批量删除{len(deleted)}份流水文件")
        background_tasks.add_task(analysis_refresh_service.refresh, project_id)
    return {
        "deleted": deleted,
        "failed": failed,
        "deleted_count": len(deleted),
        "failed_count": len(failed),
        "transaction_count": transaction_count,
        "risk_count": risk_count,
    }


@router.delete("/{source_file_id}")
def delete_file(project_id: str, source_file_id: str, background_tasks: BackgroundTasks) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    result = import_service.delete_registered_file(project_id=project_id, source_file_id=source_file_id)
    if result is None:
        raise HTTPException(status_code=404, detail="导入记录不存在或已删除")
    if result.get("transaction_count", 0):
        from app.services.analysis_refresh_service import analysis_refresh_service
        analysis_refresh_service.mark_changed(project_id, f"删除流水文件：{source_file_id}")
        background_tasks.add_task(analysis_refresh_service.refresh, project_id)
    return {"ok": True, **result}


@router.post("/{source_file_id}/open-original")
def open_original_file(project_id: str, source_file_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return import_service.open_original_file(project_id, source_file_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get("/{source_file_id}/metadata")
def original_file_metadata(project_id: str, source_file_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    source_file = import_service.get_file(project_id, source_file_id)
    if not source_file:
        raise HTTPException(status_code=404, detail="原始文件不存在或已删除")
    return {
        "id": source_file["id"],
        "original_filename": source_file["original_filename"],
        "file_type": source_file["file_type"],
        "file_sha256": source_file["file_sha256"],
        "file_size": source_file["file_size"],
    }


@router.get("/ocr/engines")
def ocr_engines(project_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    return {"engines": ocr_service.available_engines()}


@router.post("/{source_file_id}/ocr")
def ocr_file(project_id: str, source_file_id: str) -> dict:
    if not project_service.get_project(project_id):
        raise HTTPException(status_code=404, detail="项目不存在")
    try:
        return import_service.ocr_registered_file(project_id=project_id, source_file_id=source_file_id)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
