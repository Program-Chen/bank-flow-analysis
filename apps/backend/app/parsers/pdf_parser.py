from pathlib import Path

from app.parsers.base import BaseParser, ParseResult


class PdfParser(BaseParser):
    @staticmethod
    def page_tables(page):
        for table in page.extract_tables() or []:
            clean_table = [[cell.strip() if isinstance(cell, str) else cell for cell in row] for row in table]
            clean_table = [row for row in clean_table if any(cell not in (None, "") for cell in row)]
            if len(clean_table) < 2:
                continue
            headers = [str(value).strip() if value not in (None, "") else f"未命名列{index + 1}" for index, value in enumerate(clean_table[0])]
            yield headers, clean_table[1:]

    def parse(self, path: Path, *, project_id: str, source_file_id: str) -> ParseResult:
        try:
            import pdfplumber
        except ImportError as exc:
            raise RuntimeError("缺少 pdfplumber，无法解析 PDF") from exc

        pages = []
        rows = []
        text_layer_pages = 0
        with pdfplumber.open(path) as pdf:
            for page_index, page in enumerate(pdf.pages, start=1):
                text = page.extract_text() or ""
                if text.strip():
                    text_layer_pages += 1
                pages.append({"source_page": page_index, "text": text, "width": page.width, "height": page.height})
                for headers, data_rows in self.page_tables(page):
                    for row_index, values in enumerate(data_rows, start=2):
                        item = {headers[index]: values[index] if index < len(values) else None for index in range(len(headers))}
                        item["_source_page"] = page_index
                        item["_source_row"] = row_index
                        rows.append(item)
        return ParseResult(
            project_id=project_id,
            source_file_id=source_file_id,
            page_count=len(pages),
            pages=pages,
            rows=rows,
            text_layer_pages=text_layer_pages,
            ocr_required=text_layer_pages == 0,
        )
