import csv
from pathlib import Path

from app.parsers.base import BaseParser, ParseResult


class CsvParser(BaseParser):
    def parse(self, path: Path, *, project_id: str, source_file_id: str) -> ParseResult:
        with path.open("r", encoding="utf-8-sig", newline="") as file_obj:
            rows = list(csv.DictReader(file_obj))
        return ParseResult(
            project_id=project_id,
            source_file_id=source_file_id,
            row_count=len(rows),
            rows=rows,
        )

