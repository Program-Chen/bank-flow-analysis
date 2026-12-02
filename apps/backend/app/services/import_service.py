import os
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.config import settings
from app.db.sqlite import get_sqlite_connection, rows_to_dicts
from app.parsers.csv_parser import CsvParser
from app.parsers.excel_parser import ExcelParser
from app.parsers.pdf_parser import PdfParser
from app.services.field_mapping_service import build_header_mapping, rows_to_transactions
from app.services.log_service import write_operation_log
from app.services.ocr_service import ocr_service
from app.parsers.ocr_table_parser import ocr_table_parser
from app.services.task_service import task_service
from app.services.transaction_service import transaction_service
from app.utils.file_type import detect_file_type
from app.utils.hash import sha256_file
from app.utils.text import repair_mojibake_filename


class ImportService:
    ZIP_MAX_MEMBERS = 1000
    ZIP_MAX_MEMBER_SIZE = 500 * 1024 * 1024
    ZIP_MAX_TOTAL_SIZE = 2 * 1024 * 1024 * 1024
    ZIP_MAX_COMPRESSION_RATIO = 200
    ARCHIVE_MEMBER_TYPES = {"xls", "xlsx", "csv", "pdf", "jpg", "png"}

    def list_files(self, project_id: str) -> list[dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM source_files
                WHERE project_id = ? AND import_status != 'deleted'
                ORDER BY created_at DESC
                """,
                (project_id,),
            ).fetchall()
        files = rows_to_dicts(rows)
        counts = transaction_service.get_project_file_counts(project_id)
        for item in files:
            item["transaction_count"] = counts.get(item["id"], 0)
        return files

    def register_file(self, *, project_id: str, temp_path: Path, original_filename: str) -> dict:
        original_filename = repair_mojibake_filename(original_filename)
        file_hash = sha256_file(temp_path)
        file_type = detect_file_type(original_filename)
        file_size = temp_path.stat().st_size

        duplicate = self._find_duplicate(project_id, file_hash)
        if duplicate:
            duplicate["duplicate"] = True
            return duplicate

        file_id = str(uuid.uuid4())
        project_dir = settings.raw_files_dir / project_id
        project_dir.mkdir(parents=True, exist_ok=True)
        stored_name = f"{file_hash[:16]}_{Path(original_filename).name}"
        stored_path = project_dir / stored_name
        shutil.copy2(temp_path, stored_path)
        stored_path.chmod(0o444)
        document_type = self._document_type_from_name(original_filename)
        detected_bank_name = self._bank_name_from_filename(original_filename)

        with get_sqlite_connection() as conn:
            conn.execute(
                """
                INSERT INTO source_files
                (id, project_id, original_filename, stored_path, file_type, file_sha256, file_size,
                 import_status, document_type, detected_bank_name)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    file_id,
                    project_id,
                    original_filename,
                    str(stored_path),
                    file_type,
                    file_hash,
                    file_size,
                    "registered",
                    document_type,
                    detected_bank_name,
                ),
            )
            row = conn.execute("SELECT * FROM source_files WHERE id = ?", (file_id,)).fetchone()

        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="import_file",
            target_type="source_file",
            target_id=file_id,
            detail={
                "original_filename": original_filename,
                "file_sha256": file_hash,
                "file_type": file_type,
            },
        )
        result = dict(row)
        result["duplicate"] = False
        return result

    def register_zip(self, *, project_id: str, temp_path: Path, original_filename: str) -> dict:
        """安全解包并登记其中的银行材料，压缩包原件同时只读留存。"""
        archive = self.register_file(
            project_id=project_id, temp_path=temp_path, original_filename=original_filename
        )
        if archive.get("duplicate"):
            return {"archive": archive, "files": [], "errors": [], "skipped": [], "duplicate_archive": True}

        registered, errors, skipped = [], [], []
        try:
            with zipfile.ZipFile(temp_path) as package:
                members = [item for item in package.infolist() if not item.is_dir()]
                self._validate_zip_members(members)
                with TemporaryDirectory(prefix="bank-flow-zip-") as temporary_dir:
                    base = Path(temporary_dir)
                    for index, member in enumerate(members):
                        member_name = member.filename.replace("\\", "/")
                        if self._ignore_archive_member(member_name):
                            skipped.append({"filename": member_name, "reason": "隐藏文件或目录项"})
                            continue
                        file_type = detect_file_type(member_name)
                        if file_type not in self.ARCHIVE_MEMBER_TYPES:
                            skipped.append({"filename": member_name, "reason": "不支持的文件类型"})
                            continue
                        target = base / f"{index}{Path(member_name).suffix.lower()}"
                        try:
                            with package.open(member) as source, target.open("wb") as destination:
                                shutil.copyfileobj(source, destination, length=1024 * 1024)
                            result = self.register_file(
                                project_id=project_id,
                                temp_path=target,
                                original_filename=f"{Path(original_filename).name}/{member_name}",
                            )
                            registered.append(result)
                        except Exception as exc:
                            errors.append({"filename": member_name, "error": str(exc)})
        except (zipfile.BadZipFile, RuntimeError, ValueError) as exc:
            self._update_import_status(archive["id"], "archive_failed")
            raise ValueError(f"压缩包无法解析：{exc}") from exc

        self._update_import_status(archive["id"], "archive_extracted")
        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="extract_archive",
            target_type="source_file",
            target_id=archive["id"],
            detail={
                "archive": original_filename,
                "registered_count": len(registered),
                "skipped_count": len(skipped),
                "failed_count": len(errors),
            },
        )
        archive["import_status"] = "archive_extracted"
        return {"archive": archive, "files": registered, "errors": errors, "skipped": skipped, "duplicate_archive": False}

    def _validate_zip_members(self, members: list[zipfile.ZipInfo]) -> None:
        if len(members) > self.ZIP_MAX_MEMBERS:
            raise ValueError(f"包内文件超过 {self.ZIP_MAX_MEMBERS} 个")
        total_size = 0
        for member in members:
            if member.flag_bits & 0x1:
                raise ValueError(f"不支持加密压缩包：{member.filename}")
            if member.file_size > self.ZIP_MAX_MEMBER_SIZE:
                raise ValueError(f"单个文件过大：{member.filename}")
            total_size += member.file_size
            ratio = member.file_size / max(member.compress_size, 1)
            if ratio > self.ZIP_MAX_COMPRESSION_RATIO:
                raise ValueError(f"文件压缩比异常：{member.filename}")
        if total_size > self.ZIP_MAX_TOTAL_SIZE:
            raise ValueError("压缩包解压后总大小超过 2GB")

    @staticmethod
    def _ignore_archive_member(filename: str) -> bool:
        parts = Path(filename).parts
        return not parts or any(part == "__MACOSX" or part.startswith(".") for part in parts)

    def _find_duplicate(self, project_id: str, file_hash: str) -> dict | None:
        with get_sqlite_connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM source_files
                WHERE project_id = ? AND file_sha256 = ? AND import_status != 'deleted'
                LIMIT 1
                """,
                (project_id, file_hash),
            ).fetchone()
        return dict(row) if row else None

    def get_file(self, project_id: str, source_file_id: str) -> dict | None:
        with get_sqlite_connection() as conn:
            row = conn.execute(
                """
                SELECT * FROM source_files
                WHERE project_id = ? AND id = ? AND import_status != 'deleted'
                """,
                (project_id, source_file_id),
            ).fetchone()
        return dict(row) if row else None

    def open_original_file(self, project_id: str, source_file_id: str) -> dict:
        source_file = self.get_file(project_id, source_file_id)
        if not source_file:
            raise ValueError("原始文件不存在或已删除")

        path = Path(source_file["stored_path"]).resolve()
        raw_root = settings.raw_files_dir.resolve()
        if raw_root != path and raw_root not in path.parents:
            raise ValueError("原始文件路径不在受控存储目录中")
        if not path.is_file():
            raise ValueError("原始文件已丢失，请从备份恢复后重试")

        try:
            if sys.platform == "darwin":
                subprocess.Popen(["open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            elif sys.platform.startswith("win"):
                os.startfile(str(path))  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as exc:
            raise RuntimeError(f"无法调用系统默认程序打开原始文件：{exc}") from exc

        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="open_original_file",
            target_type="source_file",
            target_id=source_file_id,
            detail={"original_filename": source_file["original_filename"]},
        )
        return {"opened": True, "original_filename": source_file["original_filename"]}

    def delete_registered_file(self, *, project_id: str, source_file_id: str) -> dict | None:
        source_file = self.get_file(project_id, source_file_id)
        if not source_file:
            return None

        cleanup = transaction_service.delete_file_transactions(project_id, source_file_id)
        if cleanup.get("promoted_transaction_count"):
            from app.services.extended_field_service import extended_field_service
            from app.services.fund_source_service import fund_source_service
            fund_source_service.classify_project(project_id)
            extended_field_service.enrich_project(project_id, force=True)
        with get_sqlite_connection() as conn:
            conn.execute("DELETE FROM review_tasks WHERE project_id = ? AND source_file_id = ?", (project_id, source_file_id))
            # 仅隐藏导入记录。原始文件的只读副本保留，避免破坏证据链。
            conn.execute(
                "UPDATE source_files SET import_status = 'deleted' WHERE project_id = ? AND id = ?",
                (project_id, source_file_id),
            )

        from app.services.flow_request_service import flow_request_service
        flow_request_reconcile = flow_request_service.reconcile_deleted_import(project_id, source_file_id)
        cleanup["flow_request_reconcile"] = flow_request_reconcile

        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="delete_import_file",
            target_type="source_file",
            target_id=source_file_id,
            detail={
                "original_filename": source_file["original_filename"],
                "file_sha256": source_file["file_sha256"],
                "removed_transactions": cleanup["transaction_count"],
                "removed_risk_clues": cleanup["risk_count"],
                "flow_request_rematched_count": flow_request_reconcile["rematched_count"],
                "flow_request_reopened_count": flow_request_reconcile["reopened_count"],
                "raw_file_retained": True,
            },
        )
        return cleanup

    def parse_registered_file(
        self,
        *,
        project_id: str,
        source_file_id: str,
        template_id: str | None = None,
        canonicalize_material: bool = True,
    ) -> dict:
        source_file = self.get_file(project_id, source_file_id)
        if not source_file:
            raise ValueError("文件不存在")

        from app.services.template_service import template_service

        file_type = source_file["file_type"]
        document_type = self.classify_document(source_file)
        if document_type == "unknown" and file_type not in {"pdf", "jpg", "png"}:
            detail = "已抽样检查前80行，但没有找到可确认的交易表头；请打开文件核对内容或进入模板校准"
            self._update_parse_state(source_file_id, "needs_template_calibration", document_type=document_type, parse_error=detail)
            return {
                "source_file_id": source_file_id,
                "file_type": source_file["file_type"],
                "transaction_count": 0,
                "review_count": 0,
                "row_error_count": 0,
                "import_status": "needs_template_calibration",
                "learned_template_id": None,
            }
        if document_type not in {"transaction_statement", "unknown"}:
            material_result = {"account_count": 0, "alias_count": 0}
            if document_type == "account_information" and source_file["file_type"] in {"xls", "xlsx"}:
                from app.services.account_material_service import account_material_service
                material_result = account_material_service.ingest(source_file)
                if material_result["alias_count"] and canonicalize_material:
                    from app.services.account_canonicalization_service import account_canonicalization_service
                    account_canonicalization_service.canonicalize_project(project_id)
            self._update_parse_state(source_file_id, "reference_material", document_type=document_type, parse_error=None)
            return {
                "source_file_id": source_file_id,
                "file_type": source_file["file_type"],
                "transaction_count": 0,
                "review_count": 0,
                "row_error_count": 0,
                "import_status": "reference_material",
                "learned_template_id": None,
                "material_result": material_result,
            }
        self._update_parse_state(source_file_id, "parsing", document_type=document_type, parse_error=None)
        detected_bank_name = source_file.get("detected_bank_name") or self._bank_name_from_filename(source_file["original_filename"])
        if detected_bank_name:
            with get_sqlite_connection() as conn:
                conn.execute("UPDATE source_files SET detected_bank_name = ? WHERE id = ?", (detected_bank_name, source_file_id))
            source_file["detected_bank_name"] = detected_bank_name

        stored_path = Path(source_file["stored_path"])
        template_match = template_service.match_file(source_file)
        applied_template = template_service.get_template(template_id) if template_id else (template_match.get("best_match") if template_match.get("action") == "auto_apply" else None)
        if template_id and not applied_template:
            raise ValueError("办案人员确认的模板不存在，已停止入库")
        rejected_template_fields: list[str] = []
        if applied_template:
            safe_mapping, rejected_template_fields = self._sanitize_template_mapping(
                applied_template.get("field_mapping") or {}
            )
            applied_template = {**applied_template, "field_mapping": safe_mapping}
        if file_type == "csv":
            parse_result = CsvParser().parse(stored_path, project_id=project_id, source_file_id=source_file_id)
            rows = parse_result["rows"]
        elif file_type in {"xls", "xlsx"}:
            parse_result = ExcelParser().parse(
                stored_path,
                project_id=project_id,
                source_file_id=source_file_id,
                template_mapping=(applied_template.get("field_mapping") or None) if applied_template else None,
            )
            rows = parse_result["rows"]
        elif file_type == "pdf":
            parse_result = PdfParser().parse(stored_path, project_id=project_id, source_file_id=source_file_id)
            rows = parse_result.get("rows", [])
            if not rows:
                ocr_result = ocr_service.load_result(source_file_id)
                if not ocr_result and parse_result.get("ocr_required"):
                    self._update_import_status(source_file_id, "ocr_required")
                    if not any(engine["available"] for engine in ocr_service.available_engines()):
                        raise ValueError("PDF没有可提取的文字层，请安装可用的本地 OCR 引擎后重试")
                    ocr_result = ocr_service.process_file(stored_path, source_file_id)
                if ocr_result:
                    rows, ocr_diagnostics = ocr_table_parser.reconstruct(ocr_result, applied_template.get("field_mapping") if applied_template else None)
                    if rows:
                        parse_result["ocr_reconstructed"] = True
                        parse_result["ocr_diagnostics"] = ocr_diagnostics
                    else:
                        self._update_import_status(source_file_id, "needs_template_calibration")
                        raise ValueError("OCR已完成但无法可靠重建表格，请使用模板校准器")
                else:
                    self._update_import_status(source_file_id, "needs_template_calibration")
                    raise ValueError("PDF已提取文字但未识别到表格，请使用模板校准器")
        elif file_type in {"jpg", "png"}:
            ocr_result = ocr_service.process_file(stored_path, source_file_id)
            rows, ocr_diagnostics = ocr_table_parser.reconstruct(ocr_result, applied_template.get("field_mapping") if applied_template else None)
            if not rows:
                self._update_import_status(source_file_id, "needs_template_calibration")
                return {"source_file_id": source_file_id, "file_type": file_type, "transaction_count": 0, "review_count": 0, "row_error_count": 0, "import_status": "needs_template_calibration", "ocr": ocr_result, "ocr_diagnostics": ocr_diagnostics, "template_match": template_match}
            parse_result = {"ocr_reconstructed": True, "ocr_diagnostics": ocr_diagnostics}
        else:
            self._update_import_status(source_file_id, "unsupported")
            raise ValueError("当前阶段支持 CSV、XLS、XLSX 和文本型 PDF 解析入库")

        if not rows:
            self._update_import_status(source_file_id, "needs_template_calibration")
            raise ValueError("未识别到有效交易行，已停止入库；请检查工作表范围、表头或使用模板校准器")

        transactions, row_errors = rows_to_transactions(
            rows,
            project_id=project_id,
            source_file_id=source_file_id,
            mapping_override=self._template_header_mapping(applied_template, rows),
            direction_rules=(applied_template or {}).get("structure_features", {}).get("debit_credit_rules"),
            default_bank_name=source_file.get("detected_bank_name") or self._bank_name_from_filename(source_file["original_filename"]),
        )
        if parse_result.get("ocr_reconstructed"):
            ocr_confidence = {
                (row.get("_source_page"), row.get("_source_row")): float(row.get("_ocr_confidence") or 0)
                for row in rows
            }
            for transaction in transactions:
                confidence = ocr_confidence.get((transaction.source_page, transaction.source_row), 0)
                transaction.normalized_fields["extraction_method"] = "ocr"
                transaction.extraction_confidence = min(transaction.extraction_confidence, confidence)
                transaction.verification_status = "auto_pass" if confidence >= 0.93 else "needs_review"
        if not transactions:
            examples = "；".join(str(item.get("issue_detail") or "") for item in row_errors[:3] if item.get("issue_detail"))
            detail = f"交易表已找到，但抽样转换失败：{examples or '关键字段内容无法识别'}"
            self._update_parse_state(source_file_id, "parse_failed", parse_error=detail)
            raise ValueError(f"{detail}。请查看抽样失败原因或校准字段")
        replacement_result = transaction_service.replace_file_transactions(source_file_id, transactions)
        from app.services.bank_identifier_service import bank_identifier_service
        learned_bank_identifiers = bank_identifier_service.learn_from_transactions(source_file, transactions)
        from app.services.account_canonicalization_service import account_canonicalization_service
        account_canonicalization_service.canonicalize_project(project_id)
        dedupe_result = transaction_service.reconcile_project_duplicates(project_id)
        cross_file_duplicate_count = transaction_service.get_file_duplicate_count(project_id, source_file_id)
        canonical_ids = transaction_service.get_file_canonical_transaction_ids(project_id, source_file_id)
        review_transactions = [item for item in transactions if item.transaction_id in canonical_ids]
        # 流水中的本方户名、账号是账户归属识别的直接依据；自动结果均需人工确认。
        from app.services.entity_service import entity_service
        ownerships = entity_service.reconcile_statement_accounts(project_id, source_file_id)
        from app.services.fund_source_service import fund_source_service
        if replacement_result.get("promoted_transaction_count"):
            fund_source_count = fund_source_service.classify_project(project_id)
        else:
            fund_source_count = fund_source_service.classify_file(project_id, source_file_id)
        from app.services.extended_field_service import extended_field_service
        if replacement_result.get("promoted_transaction_count"):
            extended_field_count = extended_field_service.enrich_project(project_id, force=True)
        else:
            extended_field_count = extended_field_service.enrich_file(project_id, source_file_id)
        review_count = transaction_service.create_review_tasks_for_file(
            project_id=project_id,
            source_file_id=source_file_id,
            transactions=review_transactions,
            row_errors=row_errors,
        )
        status = "needs_review" if review_count else "parsed"
        learned_template_id = None
        using_reference_layout = applied_template and (
            applied_template.get("reference_layout_match") or template_service._reference_headers(applied_template)
        )
        if file_type in {"xls", "xlsx"} and not using_reference_layout and len(row_errors) <= max(3, int(len(rows) * 0.01)):
            learned_template_id = template_service.learn_successful_excel_template(source_file, parse_result)
        applied_template_id = (
            (applied_template.get("id") or applied_template.get("template_id")) if applied_template else learned_template_id
        )
        self._update_parse_state(
            source_file_id,
            status,
            document_type="transaction_statement",
            parse_error=None,
            applied_template_id=applied_template_id,
            parsed=True,
        )
        from app.services.flow_request_service import flow_request_service
        flow_request_sync = flow_request_service.sync_imported_accounts(project_id, source_file_id)

        write_operation_log(
            project_id=project_id,
            user_id=None,
            action_type="parse_file",
            target_type="source_file",
            target_id=source_file_id,
            detail={
                "transaction_count": len(transactions),
                "review_count": review_count,
                "row_error_count": len(row_errors),
                "template_match": template_match,
                "account_ownerships": ownerships,
                "fund_source_count": fund_source_count,
                "extended_field_count": extended_field_count,
                "flow_request_sync": flow_request_sync,
                "learned_bank_identifier_count": learned_bank_identifiers,
                "applied_template_id": (applied_template.get("id") or applied_template.get("template_id")) if applied_template else None,
                "applied_mapping": (applied_template or {}).get("field_mapping", {}),
                "rejected_template_fields": rejected_template_fields,
                "learned_template_id": learned_template_id,
                "duplicate_row_count": parse_result.get("duplicate_row_count", 0),
                "cross_file_duplicate_count": cross_file_duplicate_count,
                "dedupe_result": dedupe_result,
                "replacement_result": replacement_result,
            },
        )
        if transactions:
            from app.services.analysis_refresh_service import analysis_refresh_service
            analysis_refresh_service.mark_changed(project_id, f"流水文件入库：{source_file_id}")
        return {
            "source_file_id": source_file_id,
            "file_type": file_type,
            "transaction_count": len(transactions),
            "analysis_transaction_count": len(review_transactions),
            "cross_file_duplicate_count": cross_file_duplicate_count,
            "dedupe_result": dedupe_result,
            "review_count": review_count,
            "row_error_count": len(row_errors),
            "import_status": status,
            "template_match": template_match,
            "template_applied": bool(parse_result.get("template_applied")) if file_type in {"xls", "xlsx"} else False,
            "account_ownerships": ownerships,
            "fund_source_count": fund_source_count,
            "extended_field_count": extended_field_count,
            "flow_request_sync": flow_request_sync,
            "learned_bank_identifier_count": learned_bank_identifiers,
            "learned_template_id": learned_template_id,
        }

    def classify_document(self, source_file: dict) -> str:
        """先分流材料，避免把账户信息、征信和理财资料当成交易流水报错。"""
        named_type = self._document_type_from_name(source_file["original_filename"])
        if source_file["file_type"] in {"xls", "xlsx"}:
            try:
                from app.services.template_service import template_service
                previews = template_service._excel_preview_rows(
                    Path(source_file["stored_path"]),
                    source_file["file_type"],
                    max_rows=80,
                    max_cols=120,
                )
                has_cells = any(
                    any(value not in (None, "") for value in row)
                    for sheet in previews
                    for row in sheet["rows"]
                )
                if not has_cells:
                    named_type = "empty_workbook"
                elif any(
                    ExcelParser._is_transaction_mapping(ExcelParser._find_header(sheet["rows"])[2])
                    for sheet in previews
                ):
                    named_type = "transaction_statement"
                elif self._looks_like_account_information(previews):
                    named_type = "account_information"
            except (ValueError, RuntimeError, OSError) as exc:
                raise ValueError(f"无法判断该文件是否为银行流水：{exc}") from exc
        self._update_parse_state(source_file["id"], source_file["import_status"], document_type=named_type)
        return named_type

    @staticmethod
    def _looks_like_account_information(previews: list[dict]) -> bool:
        signatures = (
            {"卡号", "卡姓名", "主卡/附卡", "账户号（人民币）"},
            {"客户名称", "客户账号", "产品名称", "开户日期"},
        )
        for sheet in previews:
            for row in sheet["rows"][:20]:
                headers = {str(value or "").strip() for value in row if value not in (None, "")}
                if any(signature.issubset(headers) for signature in signatures):
                    return True
        return False

    def batch_parse_files(
        self,
        *,
        project_id: str,
        source_file_ids: list[str] | None,
        task_id: str,
        reparse_processed: bool = False,
    ) -> None:
        files = self.list_files(project_id)
        allowed_statuses = {"registered", "parse_failed", "needs_template_calibration", "ocr_required"}
        if source_file_ids:
            selected = [item for item in files if item["id"] in source_file_ids]
        elif reparse_processed:
            selected = [item for item in files if self._document_type_from_name(item["original_filename"]) == "transaction_statement"]
        else:
            selected = [item for item in files if item["import_status"] in allowed_statuses]
        success, review, material, failed = 0, 0, 0, []
        material_alias_count = 0
        total_transactions = 0
        total_cross_file_duplicates = 0
        flow_request_updated = 0
        try:
            for index, source_file in enumerate(selected, start=1):
                if task_service.is_cancelled(task_id):
                    return
                task_service.update(
                    task_id,
                    int((index - 1) / max(len(selected), 1) * 100),
                    f"正在识别第 {index}/{len(selected)} 份：{source_file['original_filename']}",
                )
                try:
                    result = self.parse_registered_file(
                        project_id=project_id,
                        source_file_id=source_file["id"],
                        canonicalize_material=False,
                    )
                    total_transactions += result["transaction_count"]
                    total_cross_file_duplicates += int(result.get("cross_file_duplicate_count") or 0)
                    flow_request_updated += (result.get("flow_request_sync") or {}).get("updated_count", 0)
                    if result["import_status"] == "reference_material":
                        material += 1
                        material_alias_count += (result.get("material_result") or {}).get("alias_count", 0)
                    elif result["import_status"] == "needs_review":
                        review += 1
                    elif result["import_status"] != "parsed":
                        file_state = self.get_file(project_id, source_file["id"]) or {}
                        failed.append({"source_file_id": source_file["id"], "filename": source_file["original_filename"], "error": file_state.get("parse_error") or "未能可靠识别交易，请校准模板"})
                    else:
                        success += 1
                except Exception as exc:
                    self.record_parse_failure(source_file["id"], str(exc))
                    failed.append({"source_file_id": source_file["id"], "filename": source_file["original_filename"], "error": str(exc)})
            if task_service.is_cancelled(task_id):
                return
            if material_alias_count:
                task_service.update(task_id, 98, "正在合并账号、卡号和项目中的已有账户")
                from app.services.account_canonicalization_service import account_canonicalization_service
                account_canonicalization_service.canonicalize_project(project_id)
                from app.services.flow_request_service import flow_request_service
                flow_request_updated += flow_request_service.sync_imported_accounts(project_id)["updated_count"]
            risk_count = None
            if success or review:
                task_service.update(task_id, 99, "正在把新流水纳入项目风险线索和账户画像")
                from app.services.analysis_refresh_service import analysis_refresh_service
                risk_count = analysis_refresh_service.refresh(project_id).get("risk_count", 0)
            detail = {
                "total": len(selected),
                "parsed_files": success,
                "review_files": review,
                "reference_materials": material,
                "failed_files": len(failed),
                "transaction_count": total_transactions,
                "cross_file_duplicate_count": total_cross_file_duplicates,
                "failures": failed[:30],
                "risk_count": risk_count,
                "flow_request_updated": flow_request_updated,
            }
            task_service.finish(
                task_id,
                f"批量识别完成：入库 {success + review} 份，辅助资料 {material} 份，失败 {len(failed)} 份",
                detail,
            )
        except Exception as exc:
            task_service.fail(task_id, f"批量识别任务中断：{exc}")

    def record_parse_failure(self, source_file_id: str, message: str) -> None:
        with get_sqlite_connection() as conn:
            row = conn.execute("SELECT import_status FROM source_files WHERE id = ?", (source_file_id,)).fetchone()
        expected = {"ocr_required", "needs_template_calibration", "unsupported"}
        status = row["import_status"] if row and row["import_status"] in expected else "parse_failed"
        self._update_parse_state(source_file_id, status, parse_error=message[:1000])

    @staticmethod
    def _template_header_mapping(template: dict | None, rows: list[dict]) -> dict[str, str]:
        if not template or not rows:
            return {}
        headers = set(rows[0])
        output = {}
        for field, cell in (template.get("field_mapping") or {}).items():
            if isinstance(cell, dict) and cell.get("value") in headers:
                output[field] = cell["value"]
        return output

    @staticmethod
    def _sanitize_template_mapping(field_mapping: dict) -> tuple[dict, list[str]]:
        """Discard stale template assignments that contradict an unambiguous standard header."""
        safe: dict = {}
        rejected: list[str] = []
        date_time_pair = {"transaction_date", "transaction_time"}
        for field, cell in field_mapping.items():
            header = cell.get("value") if isinstance(cell, dict) else None
            if not header:
                rejected.append(field)
                continue
            detected = build_header_mapping([str(header)])
            detected_field = next(iter(detected), None)
            if detected_field and detected_field != field and {detected_field, field} != date_time_pair:
                rejected.append(field)
                continue
            safe[field] = cell

        fields_by_header: dict[str, set[str]] = {}
        for field, cell in safe.items():
            fields_by_header.setdefault(str(cell.get("value")), set()).add(field)
        for fields in fields_by_header.values():
            conflicting_amounts = fields.intersection({"transaction_amount", "income_amount", "expense_amount"})
            if {"income_amount", "expense_amount"}.issubset(fields) or (
                "transaction_amount" in fields and len(conflicting_amounts) > 1
            ):
                for field in fields.intersection({"income_amount", "expense_amount"}):
                    safe.pop(field, None)
                    rejected.append(field)
        return safe, sorted(set(rejected))

    def ocr_registered_file(self, *, project_id: str, source_file_id: str) -> dict:
        source_file = self.get_file(project_id, source_file_id)
        if not source_file:
            raise ValueError("文件不存在")
        task_id = task_service.start(project_id, "ocr", "正在进行离线OCR识别")
        try:
            result = ocr_service.process_file(Path(source_file["stored_path"]), source_file_id)
            task_service.finish(task_id, "OCR识别完成", {"page_count": result["page_count"], "average_confidence": result["average_confidence"]})
        except Exception as exc:
            task_service.fail(task_id, str(exc))
            raise
        self._update_import_status(source_file_id, "needs_template_calibration")
        write_operation_log(project_id=project_id, user_id=None, action_type="ocr_file", target_type="source_file", target_id=source_file_id, detail={"engine": result["engine"], "page_count": result["page_count"], "average_confidence": result["average_confidence"]})
        return result

    def _update_import_status(self, source_file_id: str, status: str) -> None:
        with get_sqlite_connection() as conn:
            conn.execute(
                "UPDATE source_files SET import_status = ? WHERE id = ?",
                (status, source_file_id),
            )

    def _update_parse_state(
        self,
        source_file_id: str,
        status: str,
        *,
        document_type: str | None = None,
        parse_error: str | None = None,
        applied_template_id: str | None = None,
        parsed: bool = False,
    ) -> None:
        with get_sqlite_connection() as conn:
            conn.execute(
                """UPDATE source_files
                   SET import_status = ?,
                       document_type = COALESCE(?, document_type),
                       parse_error = ?,
                       applied_template_id = COALESCE(?, applied_template_id),
                       parsed_at = CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE parsed_at END
                   WHERE id = ?""",
                (status, document_type, parse_error, applied_template_id, int(parsed), source_file_id),
            )

    @staticmethod
    def _document_type_from_name(filename: str) -> str:
        name = filename.lower()
        if any(keyword in name for keyword in ("交易流水", "交易明细", "历史明细", "账户流水", "银行流水", "对公明细", "个人明细", "按账号查询")):
            return "transaction_statement"
        if any(keyword in name for keyword in ("账户信息", "银行账户", "开户信息", "账号信息")):
            return "account_information"
        if any(keyword in name for keyword in ("金融理财", "理财产品", "证券", "基金")):
            return "wealth_material"
        if "征信" in name:
            return "credit_report"
        return "unknown"

    @staticmethod
    def _bank_name_from_filename(filename: str) -> str | None:
        prefix = Path(filename).stem.split("_", 1)[0].strip()
        return prefix if "银行" in prefix or "信用社" in prefix else None


import_service = ImportService()
