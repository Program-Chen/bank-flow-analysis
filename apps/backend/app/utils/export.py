import re
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from app.core.config import settings


def export_path(project_code: str, title: str, extension: str) -> Path:
    def filename_part(value: str) -> str:
        cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value).strip(" .")
        return cleaned.encode("utf-8")[:90].decode("utf-8", errors="ignore") or "report"

    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{filename_part(project_code)}-{filename_part(title)}-{datetime.now():%Y%m%d%H%M%S}-{uuid4().hex[:8]}.{extension}"
    return settings.exports_dir / filename


def preserve_excel_text(workbook) -> None:
    for sheet in workbook:
        for row in sheet:
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"
