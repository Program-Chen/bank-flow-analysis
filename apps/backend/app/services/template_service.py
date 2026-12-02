import json
import hashlib
from itertools import islice
from pathlib import Path
from uuid import uuid4

import openpyxl
import pdfplumber

from app.db.sqlite import get_sqlite_connection, rows_to_dicts
from app.services.import_service import import_service
from app.services.field_mapping_service import FIELD_ALIASES, build_header_mapping, normalize_header
from app.parsers.excel_parser import ExcelParser, OLE_SIGNATURE, ZIP_SIGNATURE
from app.parsers.pdf_parser import PdfParser
from app.core.config import settings


class TemplateService:
    def match_file(self, source_file: dict) -> dict:
        """Return ranked template candidates and a transparent weighted match score."""
        templates = [template for template in self.list_templates() if template["file_type"] == source_file["file_type"]]
        reference_layouts = {template["id"]: self._reference_headers(template) for template in templates}
        fingerprint = self._fingerprint(
            Path(source_file["stored_path"]), source_file["file_type"],
            include_reference_headers=any(reference_layouts.values()),
        )
        filename_bank = Path(source_file["original_filename"]).stem.split("_", 1)[0].strip()
        detected_bank = source_file.get("detected_bank_name") or (filename_bank if "银行" in filename_bank else None)
        if detected_bank:
            fingerprint["detected_banks"] = list(dict.fromkeys([detected_bank, *fingerprint.get("detected_banks", [])]))
            fingerprint["titles"] = [detected_bank, *fingerprint.get("titles", [])]
        candidates = []
        for template in templates:
            candidate = self._score_template(template, fingerprint)
            reference_headers = reference_layouts[template["id"]]
            if reference_headers:
                exact_match = fingerprint.get("reference_headers") == [reference_headers]
                candidate["score"] = 97.0 if exact_match and not candidate["bank_conflict"] else 0.0
                candidate["reference_layout_match"] = candidate["score"] > 0
            candidates.append(candidate)
        candidates.sort(key=lambda item: item["score"], reverse=True)
        best = candidates[0] if candidates else None
        score = best["score"] if best else 0
        action = "auto_apply" if score >= 90 else "apply_with_review" if score >= 70 else "generic_recognition"
        if best:
            template_detail = self.get_template(best["template_id"])
            best["field_mapping"] = template_detail.get("field_mapping", {}) if template_detail else {}
            best["structure_features"] = template_detail.get("structure_features", {}) if template_detail else {}
        return {"fingerprint": fingerprint, "candidates": candidates[:5], "best_match": best, "action": action}

    def get_template_mapping(self, template_id: str) -> dict:
        with get_sqlite_connection() as conn:
            row = conn.execute("SELECT field_mapping_json FROM template_fingerprints WHERE id = ?", (template_id,)).fetchone()
        if not row:
            return {}
        try:
            return json.loads(row["field_mapping_json"] or "{}")
        except json.JSONDecodeError:
            return {}

    def get_template(self, template_id: str) -> dict | None:
        with get_sqlite_connection() as conn:
            row = conn.execute("SELECT * FROM template_fingerprints WHERE id = ?", (template_id,)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["field_mapping"] = self.get_template_mapping(template_id)
        try:
            result["structure_features"] = json.loads(result.get("structure_features_json") or "{}")
        except json.JSONDecodeError:
            result["structure_features"] = {}
        return result

    @staticmethod
    def _reference_headers(template: dict) -> list:
        try:
            features = json.loads(template.get("layout_features_json") or "{}")
        except json.JSONDecodeError:
            return []
        return (features.get("reference_headers") or []) if isinstance(features, dict) else []

    @staticmethod
    def reference_header_signature(values) -> tuple:
        headers = [str(value).strip() if value not in (None, "") else "" for value in values]
        mapping = build_header_mapping(headers)
        if len(mapping) < 4 or not ExcelParser._is_transaction_mapping(mapping):
            return ()
        return tuple((field, headers.index(header) + 1, normalize_header(header)) for field, header in sorted(mapping.items()))

    def _fingerprint(self, path: Path, file_type: str, *, include_reference_headers: bool = False) -> dict:
        reference_headers = set()
        if file_type in {"xlsx", "xls"}:
            headers, titles, sheets = [], [], []
            for sheet in self._excel_preview_rows(path, file_type, max_rows=80, max_cols=120):
                sheets.append(sheet["name"])
                for row in sheet["rows"]:
                    if include_reference_headers and (signature := self.reference_header_signature(row)):
                        reference_headers.add(signature)
                    values = [str(value).strip() for value in row if value not in (None, "")]
                    if values:
                        titles.extend(values[:3])
                        if len(build_header_mapping(values)) >= 2:
                            headers.extend(values)
            mapping = build_header_mapping(headers)
            detected_banks = list(dict.fromkeys(item for item in titles if "银行" in item and len(item) <= 60))
            return {"file_type": file_type, "headers": headers, "standard_fields": sorted(mapping), "titles": titles[:40], "sheets": sheets, "detected_banks": detected_banks[:10], "reference_headers": [[list(cell) for cell in signature] for signature in sorted(reference_headers)]}
        if file_type == "pdf":
            with pdfplumber.open(path) as pdf:
                first = "\n".join((page.extract_text() or "") for page in pdf.pages[:2])
                if include_reference_headers:
                    for page in pdf.pages[:2]:
                        for headers, _ in PdfParser.page_tables(page):
                            if signature := self.reference_header_signature(headers):
                                reference_headers.add(signature)
                titles = first.splitlines()[:40]
            mapping = build_header_mapping(titles)
            return {"file_type": file_type, "headers": titles, "standard_fields": sorted(mapping), "titles": titles, "sheets": [], "reference_headers": [[list(cell) for cell in signature] for signature in sorted(reference_headers)]}
        return {"file_type": file_type, "headers": [], "standard_fields": [], "titles": [], "sheets": []}

    def _score_template(self, template: dict, fingerprint: dict) -> dict:
        def load(value):
            try: return json.loads(value or "{}")
            except json.JSONDecodeError: return {}
        field_mapping = load(template.get("field_mapping_json"))
        header_features = load(template.get("header_features_json"))
        structure = load(template.get("structure_features_json"))
        text_features = load(template.get("text_features_json"))
        expected_fields = set(field_mapping) or set(header_features.get("standard_fields", []))
        found_fields = set(fingerprint["standard_fields"])
        header_score = 35 * len(expected_fields & found_fields) / max(len(expected_fields), 1)
        expected_bank = str(template.get("bank_name") or "").strip()
        all_text = " ".join(fingerprint["titles"])
        detected_banks = fingerprint.get("detected_banks", [])
        bank_known = bool(expected_bank and expected_bank not in {"未识别银行", "未知银行"})
        bank_identity_matches = bool(
            detected_banks
            and any(expected_bank in item or item in expected_bank for item in detected_banks)
        )
        bank_compatible = not detected_banks or not bank_known or bank_identity_matches
        bank_score = 25 if bank_known and bank_compatible and expected_bank in all_text else 0
        position_hits = 0
        for field, cell in field_mapping.items():
            if isinstance(cell, dict) and cell.get("value"):
                position_hits += int(normalize_header(str(cell["value"])) in {normalize_header(item) for item in fingerprint["headers"]})
        position_score = 20 * position_hits / max(len(field_mapping), 1)
        expected_sheets = structure.get("sheets", [])
        structure_score = 10 if not expected_sheets or set(expected_sheets) & set(fingerprint["sheets"]) else 0
        keywords = text_features.get("keywords", []) if isinstance(text_features, dict) else []
        title_score = 10 * sum(1 for item in keywords if str(item) in all_text) / max(len(keywords), 1) if keywords else 0
        score = round(bank_score + header_score + position_score + structure_score + title_score, 1)
        confirmed = bool(structure.get("confirmed_by_user"))
        expected_headers = {normalize_header(str(cell.get("value"))) for cell in field_mapping.values() if isinstance(cell, dict) and cell.get("value")}
        found_headers = {normalize_header(item) for item in fingerprint["headers"]}
        # 文件中找不到银行身份时，不能仅凭表头就强行套用某家银行的人工确认模板。
        if confirmed and (not bank_known or bank_identity_matches) and expected_headers and expected_headers.issubset(found_headers):
            score = max(score, 98.0)
        if not bank_compatible:
            score = min(score, 69.0)
        return {"template_id": template["id"], "template_name": template["template_name"], "bank_name": template["bank_name"], "score": score,
                "bank_conflict": not bank_compatible, "detected_banks": detected_banks,
                "basis": {"bank_name": round(bank_score, 1), "headers": round(header_score, 1), "field_position": round(position_score, 1), "structure": round(structure_score, 1), "title_or_logo": round(title_score, 1)}}
    def list_templates(self) -> list[dict]:
        with get_sqlite_connection() as conn:
            rows = conn.execute("SELECT * FROM template_fingerprints WHERE enabled = 1 ORDER BY updated_at DESC").fetchall()
        return rows_to_dicts(rows)

    def preview_file(self, project_id: str, source_file_id: str) -> dict:
        source_file = import_service.get_file(project_id, source_file_id)
        if not source_file:
            raise ValueError("文件不存在")
        path = Path(source_file["stored_path"])
        if not path.exists():
            raise ValueError("原始文件不存在")
        file_type = source_file["file_type"].lower()
        if file_type in {"xlsx", "xls"}:
            sheets = []
            suggested_mapping = {}
            detected_bank_name = ""
            for sheet in self._excel_preview_rows(path, file_type, max_rows=120, max_cols=80):
                rows = []
                raw_rows = sheet["rows"]
                header_index, headers, header_mapping = ExcelParser._find_header(raw_rows[:80])
                for field, aliases in FIELD_ALIASES.items():
                    normalized_aliases = {normalize_header(alias) for alias in aliases}
                    candidates = [header for header in headers if normalize_header(header) in normalized_aliases]
                    if len(candidates) > 1:
                        header_mapping[field] = max(
                            candidates,
                            key=lambda header: sum(
                                1 for row in raw_rows[header_index + 1:]
                                if headers.index(header) < len(row) and row[headers.index(header)] not in (None, "")
                            ),
                        )
                for field, header in header_mapping.items():
                    if header in headers:
                        column = headers.index(header) + 1
                        suggested_mapping[field] = {"scope": sheet["name"], "row": header_index + 1, "column": column, "value": header, "label": f"{sheet['name']} / 第{header_index + 1}行第{column}列：{header}"}
                for row_index, row in enumerate(raw_rows, start=1):
                    values = ["" if value is None else str(value) for value in row]
                    if any(values):
                        rows.append({"row": row_index, "values": values})
                        if not detected_bank_name:
                            detected_bank_name = next((value for value in values if "银行" in value and len(value) <= 40), "")
                sheets.append({"name": sheet["name"], "max_row": sheet["max_row"], "max_column": sheet["max_column"], "rows": rows})
            return {"file_type": file_type, "filename": source_file["original_filename"], "sheets": sheets, "pages": [], "suggested_mapping": suggested_mapping, "detected_bank_name": detected_bank_name,
                    "suggested_direction_rules": {"income_values": ["进", "入", "贷", "收入", "贷方"], "expense_values": ["出", "借", "支出", "借方"]}}
        if file_type == "pdf":
            ocr_path = settings.ocr_dir / f"{source_file_id}.json"
            if ocr_path.exists():
                result = json.loads(ocr_path.read_text(encoding="utf-8"))
                pages = [{"page": page["page"], "width": None, "height": None, "text": page["text"], "lines": page["lines"], "ocr": True} for page in result.get("pages", [])]
                return {"file_type": file_type, "filename": source_file["original_filename"], "sheets": [], "pages": pages}
            pages = []
            with pdfplumber.open(path) as pdf:
                for index, page in enumerate(pdf.pages, start=1):
                    text = page.extract_text() or ""
                    pages.append({"page": index, "width": page.width, "height": page.height, "text": text, "lines": text.splitlines()[:160]})
            return {"file_type": file_type, "filename": source_file["original_filename"], "sheets": [], "pages": pages}
        if file_type in {"jpg", "png"}:
            ocr_path = settings.ocr_dir / f"{source_file_id}.json"
            if not ocr_path.exists():
                raise ValueError("请先执行OCR识别，再进行图片模板校准")
            result = json.loads(ocr_path.read_text(encoding="utf-8"))
            pages = [{"page": page["page"], "width": None, "height": None, "text": page["text"], "lines": page["lines"], "ocr": True} for page in result.get("pages", [])]
            return {"file_type": file_type, "filename": source_file["original_filename"], "sheets": [], "pages": pages}
        raise ValueError("当前模板校准器支持 XLS/XLSX 和文本型 PDF")

    @staticmethod
    def _excel_preview_rows(path: Path, file_type: str, *, max_rows: int, max_cols: int) -> list[dict]:
        """只抽取工作簿开头少量行，供模板识别和校准预览使用。"""
        with path.open("rb") as stream:
            signature = stream.read(8)
        if signature == OLE_SIGNATURE or (file_type == "xls" and not signature.startswith(ZIP_SIGNATURE)):
            try:
                import xlrd
                workbook = xlrd.open_workbook(path, on_demand=True)
            except Exception as exc:
                if file_type == "xlsx":
                    try:
                        with ExcelParser.convert_ole_workbook(path) as converted_path:
                            return TemplateService._excel_preview_rows(
                                converted_path,
                                "xlsx",
                                max_rows=max_rows,
                                max_cols=max_cols,
                            )
                    except ValueError as convert_exc:
                        raise ValueError(f"该 XLSX 实际为异常复合文档，自动转换未成功：{convert_exc}") from exc
                raise ValueError(f"旧版 XLS 文件无法打开，文件可能损坏或受密码保护：{exc}") from exc
            try:
                return [
                    {
                        "name": sheet.name,
                        "max_row": sheet.nrows,
                        "max_column": sheet.ncols,
                        "rows": [
                            tuple(sheet.cell_value(row, col) for col in range(min(sheet.ncols, max_cols)))
                            for row in range(min(sheet.nrows, max_rows))
                        ],
                    }
                    for sheet in workbook.sheets()
                ]
            finally:
                workbook.release_resources()

        try:
            workbook_stream = path.open("rb") if file_type == "xls" else None
            workbook = openpyxl.load_workbook(workbook_stream or path, read_only=True, data_only=True)
        except Exception as exc:
            raise ValueError("文件不是可读取的标准 XLSX，可能被改名、损坏或加密，请在 Excel 中另存为未加密的 XLSX 后重试") from exc
        try:
            previews = []
            for sheet in workbook.worksheets:
                ExcelParser._repair_broken_dimensions(sheet)
                rows = list(islice(sheet.iter_rows(max_col=max_cols, values_only=True), max_rows))
                previews.append({"name": sheet.title, "max_row": sheet.max_row, "max_column": sheet.max_column, "rows": rows})
            return previews
        finally:
            workbook.close()
            if workbook_stream:
                workbook_stream.close()

    def create_template(self, payload: dict) -> dict:
        template_id = str(uuid4())
        with get_sqlite_connection() as conn:
            conn.execute(
                """INSERT INTO template_fingerprints
                (id, bank_name, template_name, template_version, file_type, export_channel,
                 orientation, page_size, text_features_json, header_features_json,
                 layout_features_json, structure_features_json, field_mapping_json, match_threshold)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (template_id, payload.get("bank_name") or "未识别银行", payload["template_name"],
                 payload.get("template_version") or "1.0", payload["file_type"], payload.get("export_channel"),
                 payload.get("orientation"), payload.get("page_size"),
                 json.dumps(payload.get("text_features", {}), ensure_ascii=False),
                 json.dumps(payload.get("header_features", {"standard_fields": list(payload.get("field_mapping", {}).keys())}), ensure_ascii=False),
                 json.dumps(payload.get("layout_features", {}), ensure_ascii=False),
                 json.dumps(payload.get("structure_features", {}), ensure_ascii=False),
                 json.dumps(payload.get("field_mapping", {}), ensure_ascii=False), payload.get("match_threshold", 70)))
            row = conn.execute("SELECT * FROM template_fingerprints WHERE id = ?", (template_id,)).fetchone()
        return dict(row)

    def learn_successful_excel_template(self, source_file: dict, parse_result: dict) -> str | None:
        """成功解析后沉淀不含案件个人信息的通用表头模板。"""
        selected = parse_result.get("selected_sheets") or []
        if not selected:
            return None
        primary = max(selected, key=lambda item: item.get("row_count", 0))
        mapping = primary.get("mapping") or {}
        headers = primary.get("headers") or []
        if "transaction_date" not in mapping or not {"transaction_amount", "income_amount", "expense_amount"}.intersection(mapping):
            return None
        signature_payload = sorted((field, normalize_header(str(header))) for field, header in mapping.items())
        signature = hashlib.sha256(json.dumps(signature_payload, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
        bank_name = source_file.get("detected_bank_name") or "未识别银行"
        for template in self.list_templates():
            try:
                structure = json.loads(template.get("structure_features_json") or "{}")
            except json.JSONDecodeError:
                structure = {}
            if template.get("bank_name") == bank_name and structure.get("auto_signature") == signature:
                return template["id"]
        header_row = int(primary.get("header_row") or 1)
        field_mapping = {}
        for field, header in mapping.items():
            if header not in headers:
                continue
            column = headers.index(header) + 1
            field_mapping[field] = {
                "scope": primary.get("name") or "交易流水",
                "row": header_row,
                "column": column,
                "value": header,
                "label": f"通用表头第{column}列：{header}",
            }
        created = self.create_template({
            "bank_name": bank_name or "未识别银行",
            "template_name": f"{bank_name or '银行'}通用交易流水-{signature[:6]}",
            "template_version": "自动学习1.0",
            "file_type": source_file["file_type"],
            "export_channel": "银行或司法查询导出",
            "text_features": {"keywords": [bank_name, "交易流水"] if bank_name else ["交易流水"]},
            "header_features": {"standard_fields": sorted(mapping), "headers": headers},
            "structure_features": {
                "auto_learned": True,
                "auto_signature": signature,
                "sheets": [primary.get("name")] if primary.get("name") else [],
                "debit_credit_rules": {
                    "income_values": ["进", "入", "贷", "收入", "贷方"],
                    "expense_values": ["出", "借", "支出", "借方"],
                },
            },
            "field_mapping": field_mapping,
            "match_threshold": 90,
        })
        return created["id"]

    def update_template(self, template_id: str, payload: dict) -> dict | None:
        with get_sqlite_connection() as conn:
            current = conn.execute("SELECT * FROM template_fingerprints WHERE id = ?", (template_id,)).fetchone()
            if not current:
                return None
            conn.execute(
                """UPDATE template_fingerprints SET template_name = ?, bank_name = ?, template_version = ?,
                          field_mapping_json = ?, header_features_json = ?, structure_features_json = ?,
                          match_threshold = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?""",
                (payload.get("template_name") or current["template_name"], payload.get("bank_name") or current["bank_name"],
                 payload.get("template_version") or current["template_version"],
                 json.dumps(payload.get("field_mapping", self.get_template_mapping(template_id)), ensure_ascii=False),
                 json.dumps(payload.get("header_features", {}), ensure_ascii=False),
                 json.dumps(payload.get("structure_features", {}), ensure_ascii=False),
                 payload.get("match_threshold", current["match_threshold"]), template_id),
            )
            row = conn.execute("SELECT * FROM template_fingerprints WHERE id = ?", (template_id,)).fetchone()
        return dict(row)


template_service = TemplateService()
