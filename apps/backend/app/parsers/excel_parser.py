from itertools import islice
from pathlib import Path
from contextlib import contextmanager
import shutil
import subprocess
import tempfile
from zipfile import BadZipFile

from app.parsers.base import BaseParser, ParseResult
from app.services.field_mapping_service import build_header_mapping


OLE_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
ZIP_SIGNATURE = b"PK\x03\x04"


class ExcelParser(BaseParser):
    def parse(self, path: Path, *, project_id: str, source_file_id: str, template_mapping: dict | None = None) -> ParseResult:
        with path.open("rb") as stream:
            signature = stream.read(8)
        if signature == OLE_SIGNATURE or (path.suffix.lower() == ".xls" and not signature.startswith(ZIP_SIGNATURE)):
            return self._parse_legacy_workbook(
                path,
                project_id=project_id,
                source_file_id=source_file_id,
                template_mapping=template_mapping,
                extension_mismatch=path.suffix.lower() != ".xls",
            )

        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise RuntimeError("缺少 openpyxl，无法解析 Excel") from exc

        try:
            workbook_stream = path.open("rb") if path.suffix.lower() == ".xls" else None
            workbook = load_workbook(workbook_stream or path, read_only=True, data_only=True)
        except BadZipFile as exc:
            raise ValueError(
                "文件扩展名为 XLSX，但内容不是标准 XLSX 工作簿；可能被改名、损坏或加密，请在 Excel 中另存为未加密的 XLSX 后重试"
            ) from exc
        try:
            for sheet in workbook.worksheets:
                self._repair_broken_dimensions(sheet)
            candidates = self._template_candidates(workbook, template_mapping) if template_mapping else []
            template_applied = bool(candidates)
            if not candidates:
                for sheet in workbook.worksheets:
                    preview = list(islice(sheet.iter_rows(min_row=1, max_col=120, values_only=True), 80))
                    header_index, headers, mapping = self._find_header(preview)
                    if not self._is_transaction_mapping(mapping):
                        continue
                    score = self._score_sheet(mapping, sheet.max_row or len(preview))
                    if score >= 4:
                        candidates.append({
                            "sheet": sheet,
                            "header_index": header_index,
                            "headers": headers,
                            "mapping": mapping,
                            "score": score,
                            "context": self._extract_sheet_context(preview[:header_index]),
                        })

            candidates.sort(key=lambda item: item["score"], reverse=True)
            data_rows = []
            selected_sheets = []
            first_sheet_by_row: dict[tuple, str] = {}
            duplicate_row_count = 0
            for candidate in candidates:
                sheet = candidate["sheet"]
                accepted_for_sheet = 0
                rows = sheet.iter_rows(
                    min_row=candidate["header_index"] + 2,
                    max_col=max(len(candidate["headers"]), 1),
                    values_only=True,
                )
                for source_row, row in enumerate(rows, start=candidate["header_index"] + 2):
                    if not any(value not in (None, "") for value in row):
                        continue
                    fingerprint = self._row_fingerprint(row, candidate.get("context") or {})
                    first_sheet = first_sheet_by_row.get(fingerprint)
                    if first_sheet is not None and first_sheet != sheet.title:
                        duplicate_row_count += 1
                        continue
                    first_sheet_by_row.setdefault(fingerprint, sheet.title)
                    item = {
                        candidate["headers"][col_index]: value
                        for col_index, value in enumerate(row)
                        if col_index < len(candidate["headers"])
                    }
                    item["_source_row"] = source_row
                    item["_source_sheet"] = sheet.title
                    self._apply_sheet_context(item, candidate.get("context") or {}, candidate["mapping"])
                    data_rows.append(item)
                    accepted_for_sheet += 1
                if accepted_for_sheet:
                    selected_sheets.append({
                        "name": sheet.title,
                        "score": candidate["score"],
                        "mapping": candidate["mapping"],
                        "headers": candidate["headers"],
                        "header_row": candidate["header_index"] + 1,
                        "row_count": accepted_for_sheet,
                    })

            return ParseResult(
                project_id=project_id,
                source_file_id=source_file_id,
                row_count=len(data_rows),
                rows=data_rows,
                selected_sheets=selected_sheets,
                worksheet_count=len(workbook.worksheets),
                template_applied=template_applied,
                duplicate_row_count=duplicate_row_count,
            )
        finally:
            workbook.close()
            if workbook_stream:
                workbook_stream.close()

    def _parse_legacy_workbook(
        self, path: Path, *, project_id: str, source_file_id: str,
        template_mapping: dict | None, extension_mismatch: bool,
    ) -> ParseResult:
        try:
            import xlrd
        except ImportError as exc:
            raise RuntimeError("这是旧版 XLS 工作簿，但系统尚未安装 XLS 兼容读取器") from exc
        try:
            workbook = xlrd.open_workbook(path, on_demand=True)
        except Exception as exc:
            if extension_mismatch:
                return self._parse_converted_ole_workbook(
                    path,
                    project_id=project_id,
                    source_file_id=source_file_id,
                    template_mapping=template_mapping,
                )
            raise ValueError(f"旧版 XLS 文件无法打开，文件可能损坏或受密码保护：{exc}") from exc

        try:
            candidates = []
            for sheet in workbook.sheets():
                preview = [
                    tuple(sheet.cell_value(row, col) for col in range(min(sheet.ncols, 120)))
                    for row in range(min(sheet.nrows, 80))
                ]
                header_index, headers, mapping = self._find_header(preview)
                if not self._is_transaction_mapping(mapping):
                    continue
                candidates.append({
                    "sheet": sheet,
                    "header_index": header_index,
                    "headers": headers,
                    "mapping": mapping,
                    "score": self._score_sheet(mapping, sheet.nrows),
                    "context": self._extract_sheet_context(preview[:header_index]),
                })
            candidates.sort(key=lambda item: item["score"], reverse=True)
            data_rows, selected_sheets = [], []
            first_sheet_by_row: dict[tuple, str] = {}
            duplicate_row_count = 0
            for candidate in candidates:
                sheet = candidate["sheet"]
                accepted = 0
                for row_index in range(candidate["header_index"] + 1, sheet.nrows):
                    values = tuple(sheet.cell_value(row_index, col) for col in range(len(candidate["headers"])))
                    if not any(value not in (None, "") for value in values):
                        continue
                    fingerprint = self._row_fingerprint(values, candidate.get("context") or {})
                    first_sheet = first_sheet_by_row.get(fingerprint)
                    if first_sheet is not None and first_sheet != sheet.name:
                        duplicate_row_count += 1
                        continue
                    first_sheet_by_row.setdefault(fingerprint, sheet.name)
                    item = {candidate["headers"][index]: value for index, value in enumerate(values)}
                    item["_source_row"] = row_index + 1
                    item["_source_sheet"] = sheet.name
                    self._apply_sheet_context(item, candidate.get("context") or {}, candidate["mapping"])
                    data_rows.append(item)
                    accepted += 1
                if accepted:
                    selected_sheets.append({
                        "name": sheet.name,
                        "score": candidate["score"],
                        "mapping": candidate["mapping"],
                        "headers": candidate["headers"],
                        "header_row": candidate["header_index"] + 1,
                        "row_count": accepted,
                    })
            return ParseResult(
                project_id=project_id,
                source_file_id=source_file_id,
                row_count=len(data_rows),
                rows=data_rows,
                selected_sheets=selected_sheets,
                worksheet_count=workbook.nsheets,
                template_applied=bool(template_mapping and candidates),
                duplicate_row_count=duplicate_row_count,
            )
        finally:
            workbook.release_resources()

    def _parse_converted_ole_workbook(
        self, path: Path, *, project_id: str, source_file_id: str, template_mapping: dict | None,
    ) -> ParseResult:
        with self.convert_ole_workbook(path) as converted_path:
            return self.parse(
                converted_path,
                project_id=project_id,
                source_file_id=source_file_id,
                template_mapping=template_mapping,
            )

    @staticmethod
    @contextmanager
    def convert_ole_workbook(path: Path):
        """将少数使用 XLSX 扩展名的 WPS/OLE 工作簿转换为标准 XLSX。"""
        executable = shutil.which("soffice") or shutil.which("libreoffice")
        if not executable:
            raise ValueError("文件实际为 WPS/OLE 复合工作簿，当前电脑未安装可用的本地格式转换组件")
        with tempfile.TemporaryDirectory(prefix="bank-xlsx-") as temp_dir:
            output_dir = Path(temp_dir)
            profile_dir = output_dir / "office-profile"
            try:
                completed = subprocess.run(
                    [
                        executable,
                        f"-env:UserInstallation={profile_dir.as_uri()}",
                        "--headless",
                        "--convert-to", "xlsx",
                        "--outdir", str(output_dir),
                        str(path),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=90,
                    check=False,
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise ValueError(f"本地办公组件转换该异常工作簿失败：{exc}") from exc
            candidates = [item for item in output_dir.glob("*.xlsx") if item.is_file()]
            if completed.returncode != 0 or not candidates:
                detail = (completed.stderr or completed.stdout or "无法读取工作簿内容").strip().splitlines()[-1]
                raise ValueError(f"文件可能已加密、损坏或不是有效工作簿，本地转换失败：{detail}")
            yield candidates[0]

    @staticmethod
    def _repair_broken_dimensions(sheet) -> bool:
        try:
            broken = sheet.calculate_dimension() == "A1:A1" and sheet.max_row == 1 and sheet.max_column == 1
        except (AttributeError, ValueError):
            broken = False
        if broken and hasattr(sheet, "reset_dimensions"):
            sheet.reset_dimensions()
            return True
        return False

    def _template_candidates(self, workbook, template_mapping: dict) -> list[dict]:
        cells = [item for item in template_mapping.values() if isinstance(item, dict) and item.get("scope") and item.get("row") and item.get("column")]
        if not cells:
            return []
        by_scope: dict[str, list[tuple[str, dict]]] = {}
        for field, cell in template_mapping.items():
            if isinstance(cell, dict) and cell.get("scope") and cell.get("row") and cell.get("column"):
                by_scope.setdefault(str(cell["scope"]), []).append((field, cell))
        candidates = []
        for scope, fields in by_scope.items():
            sheet = next((item for item in workbook.worksheets if item.title == scope), None)
            if not sheet:
                expected = {str(cell.get("value") or "").strip() for _, cell in fields}
                for item in workbook.worksheets:
                    preview = list(islice(item.iter_rows(min_row=1, max_col=120, values_only=True), 80))
                    _, headers, _ = self._find_header(preview)
                    if expected and expected.issubset(set(headers)):
                        sheet = item
                        break
            if not sheet:
                continue
            header_row = min(int(cell["row"]) for _, cell in fields)
            if sheet.max_row is not None and sheet.max_row <= header_row:
                continue
            raw_headers = next(sheet.iter_rows(min_row=header_row, max_row=header_row, max_col=120, values_only=True))
            headers = [str(value).strip() if value not in (None, "") else f"未命名列{index + 1}" for index, value in enumerate(raw_headers)]
            mapping = {}
            for field, cell in fields:
                column = int(cell["column"]) - 1
                if 0 <= column < len(headers):
                    mapping[field] = headers[column]
            if self._is_transaction_mapping(mapping):
                preview = list(islice(sheet.iter_rows(min_row=1, max_row=max(header_row - 1, 1), max_col=120, values_only=True), 80))
                candidates.append({
                    "sheet": sheet, "header_index": header_row - 1, "headers": headers,
                    "mapping": mapping, "score": 100, "context": self._extract_sheet_context(preview),
                })
        return candidates

    @staticmethod
    def _find_header(preview: list[tuple]) -> tuple[int, list[str], dict[str, str]]:
        best = (0, [], {})
        for index, row in enumerate(preview):
            headers = [str(value).strip() if value not in (None, "") else f"未命名列{col_index + 1}" for col_index, value in enumerate(row)]
            mapping = build_header_mapping(headers)
            if len(mapping) > len(best[2]):
                best = (index, headers, mapping)
        return best

    @staticmethod
    def _is_transaction_mapping(mapping: dict[str, str]) -> bool:
        return bool(
            "transaction_date" in mapping
            and {"transaction_amount", "income_amount", "expense_amount"}.intersection(mapping)
        )

    @staticmethod
    def _score_sheet(mapping: dict[str, str], row_count: int) -> int:
        required = {"transaction_date", "transaction_amount", "income_amount", "expense_amount", "balance"}
        score = len(mapping)
        if "transaction_date" in mapping and "balance" in mapping:
            score += 2
        if required.intersection(mapping):
            score += 1
        if row_count > 10:
            score += 1
        return score

    @staticmethod
    def _extract_sheet_context(rows: list[tuple]) -> dict[str, str]:
        context: dict[str, str] = {}
        key_map = {
            "客户名称": "account_name", "账户名称": "account_name", "账户户名": "account_name", "户名": "account_name",
            "客户账号": "account_number", "账户账号": "account_number", "银行账号": "account_number", "本方账号": "account_number",
            "开户机构": "bank_name", "开户行": "bank_name", "银行名称": "bank_name",
        }
        for row in rows:
            values = list(row)
            for index, value in enumerate(values[:-1]):
                standard = key_map.get(str(value or "").strip())
                candidate = values[index + 1]
                if standard and candidate not in (None, "") and standard not in context:
                    context[standard] = str(candidate).strip()
        return context

    @staticmethod
    def _apply_sheet_context(item: dict, context: dict[str, str], mapping: dict[str, str]) -> None:
        fallback_headers = {"account_name": "本方户名", "account_number": "本方账号", "bank_name": "银行名称"}
        for standard, header in fallback_headers.items():
            value = context.get(standard)
            existing_header = mapping.get(standard)
            if value and (not existing_header or not item.get(existing_header)):
                item[header] = value

    @staticmethod
    def _row_fingerprint(values, context: dict[str, str]) -> tuple:
        """跨表去重时带上账户上下文，避免误删不同账户中数值恰好相同的交易。"""
        raw = tuple(str(value).strip() if value not in (None, "") else "" for value in values)
        account_context = tuple(
            str(context.get(field) or "").strip()
            for field in ("account_name", "account_number", "bank_name")
        )
        return (*raw, "__account_context__", *account_context)
