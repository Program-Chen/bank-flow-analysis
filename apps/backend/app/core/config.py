import os
from pathlib import Path
from dataclasses import dataclass, field


@dataclass
class Settings:
    app_name: str = "bank-flow-analysis"
    api_prefix: str = "/api"
    offline_mode: bool = True
    duckdb_memory_limit: str = field(
        default_factory=lambda: os.getenv("BANK_FLOW_DUCKDB_MEMORY_LIMIT", "2GB")
    )
    duckdb_threads: int = field(
        default_factory=lambda: max(1, min(int(os.getenv("BANK_FLOW_DUCKDB_THREADS", "4")), 8))
    )
    root_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv("BANK_FLOW_ROOT_DIR", Path(__file__).resolve().parents[4])
        ).expanduser().resolve()
    )

    @property
    def data_dir(self) -> Path:
        return self.root_dir / "data"

    @property
    def raw_files_dir(self) -> Path:
        return self.data_dir / "raw_files"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def ocr_dir(self) -> Path:
        return self.data_dir / "ocr"

    @property
    def sqlite_path(self) -> Path:
        return self.data_dir / "app.sqlite"

    @property
    def duckdb_path(self) -> Path:
        return self.data_dir / "analysis.duckdb"

    @property
    def duckdb_temp_dir(self) -> Path:
        return self.data_dir / "duckdb_tmp"


settings = Settings()


def ensure_data_dirs() -> None:
    for path in (
        settings.data_dir,
        settings.raw_files_dir,
        settings.exports_dir,
        settings.logs_dir,
        settings.ocr_dir,
        settings.duckdb_temp_dir,
    ):
        path.mkdir(parents=True, exist_ok=True)
