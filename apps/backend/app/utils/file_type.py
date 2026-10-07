from pathlib import Path


SUPPORTED_EXTENSIONS = {
    ".xls": "xls",
    ".xlsx": "xlsx",
    ".csv": "csv",
    ".pdf": "pdf",
    ".jpg": "jpg",
    ".jpeg": "jpg",
    ".png": "png",
    ".zip": "zip",
}


def detect_file_type(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    return SUPPORTED_EXTENSIONS.get(suffix, "unknown")

