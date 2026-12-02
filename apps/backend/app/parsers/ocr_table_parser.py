import re

from app.services.field_mapping_service import build_header_mapping

DATE_CELL = re.compile(r"^(?:\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}|\d{8})(?!\d)")


class OcrTableParser:
    """Conservative OCR table reconstruction. Ambiguous pages return no rows for calibration."""
    def reconstruct(self, ocr_result: dict, template_mapping: dict | None = None) -> tuple[list[dict], dict]:
        rows: list[dict] = []
        diagnostics = {"pages": [], "reconstructed_rows": 0, "requires_calibration": False}
        for page in ocr_result.get("pages", []):
            page_rows, detail = self._reconstruct_page(page, template_mapping or {})
            rows.extend(page_rows)
            diagnostics["pages"].append(detail)
        if any(page.get("ambiguous_row") for page in diagnostics["pages"]):
            rows = []
        diagnostics["reconstructed_rows"] = len(rows)
        diagnostics["requires_calibration"] = not bool(rows)
        return rows, diagnostics

    def _reconstruct_page(self, page: dict, template_mapping: dict) -> tuple[list[dict], dict]:
        tokens = [item for item in page.get("lines", []) if item.get("text")]
        grouped = self._group_by_row(tokens)
        text_rows = [[item["text"] for item in row] for row in grouped]
        header_index, headers, mapping = self._find_header(text_rows)
        template_headers = self._template_headers(page.get("page"), template_mapping)
        if template_headers:
            header_index, headers, mapping = template_headers
        detail = {"page": page.get("page"), "token_count": len(tokens), "header_row": header_index + 1 if headers else None, "mapping": mapping}
        if not headers or "transaction_date" not in mapping or not {"transaction_amount", "income_amount", "expense_amount"}.intersection(mapping):
            return [], detail
        output = []
        date_column = headers.index(mapping["transaction_date"])
        for index, values in enumerate(text_rows[header_index + 1:], start=header_index + 2):
            if len(values) != len(headers):
                if any(DATE_CELL.match(value.strip()) for value in values):
                    detail["ambiguous_row"] = index
                    return [], detail
                continue
            if not DATE_CELL.match(values[date_column].strip()):
                continue
            row = dict(zip(headers, values))
            row["_source_page"] = page.get("page")
            row["_source_row"] = index
            row["_ocr_confidence"] = round(sum(float(item.get("confidence") or 0) for item in grouped[index - 1]) / max(len(grouped[index - 1]), 1), 4)
            output.append(row)
        return output, detail

    @staticmethod
    def _template_headers(page_number: int | None, template_mapping: dict) -> tuple[int, list[str], dict[str, str]] | None:
        fields = []
        for field, cell in template_mapping.items():
            if not isinstance(cell, dict) or not cell.get("value"):
                continue
            scope = str(cell.get("scope") or "")
            if scope in {f"page-{page_number}", f"page_{page_number}"}:
                fields.append((field, str(cell["value"]), int(cell.get("column") or 0)))
        if "transaction_date" not in {field for field, _, _ in fields} or not {"transaction_amount", "income_amount", "expense_amount"}.intersection({field for field, _, _ in fields}):
            return None
        fields.sort(key=lambda item: item[2])
        headers = [value for _, value, _ in fields]
        return 0, headers, {field: value for field, value, _ in fields}

    def _group_by_row(self, tokens: list[dict]) -> list[list[dict]]:
        # Vision/Paddle coordinates use x, y, width, height. Without coordinates, treat one OCR line as one row.
        if not all(item.get("box") for item in tokens):
            return [[item] for item in tokens]
        buckets: list[list[dict]] = []
        for token in sorted(tokens, key=lambda item: (item["box"][1], item["box"][0])):
            y = token["box"][1] + token["box"][3] / 2
            for bucket in buckets:
                sample = bucket[0]["box"]
                sample_y = sample[1] + sample[3] / 2
                tolerance = max(12, sample[3] * 0.7)
                if abs(y - sample_y) <= tolerance:
                    bucket.append(token)
                    break
            else:
                buckets.append([token])
        return [sorted(bucket, key=lambda item: item["box"][0]) for bucket in buckets]

    def _find_header(self, text_rows: list[list[str]]) -> tuple[int, list[str], dict[str, str]]:
        best = (0, [], {})
        for index, values in enumerate(text_rows[:40]):
            headers = [str(value).strip() if value else f"未命名列{column + 1}" for column, value in enumerate(values)]
            mapping = build_header_mapping(headers)
            if len(mapping) > len(best[2]):
                best = (index, headers, mapping)
        return best


ocr_table_parser = OcrTableParser()
