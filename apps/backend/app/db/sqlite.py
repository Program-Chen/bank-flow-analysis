import sqlite3
from pathlib import Path
from typing import Iterable

from app.core.config import settings, ensure_data_dirs


class ManagedConnection(sqlite3.Connection):
    def __exit__(self, exc_type, exc_value, traceback):
        try:
            return super().__exit__(exc_type, exc_value, traceback)
        finally:
            self.close()


def get_sqlite_connection() -> sqlite3.Connection:
    ensure_data_dirs()
    conn = sqlite3.connect(settings.sqlite_path, factory=ManagedConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def run_sqlite_migrations() -> None:
    migration_dir = Path(__file__).resolve().parents[2] / "migrations"
    migration_files = sorted(migration_dir.glob("*_sqlite.sql"))
    with get_sqlite_connection() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (filename TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        applied = {row[0] for row in conn.execute("SELECT filename FROM schema_migrations").fetchall()}
        for migration in migration_files:
            if migration.name in applied:
                continue
            script = migration.read_text(encoding="utf-8")
            if migration.name == "037_expand_card_bin_catalog_sqlite.sql":
                conn.executescript(
                    f"BEGIN IMMEDIATE;\n{script}\n"
                    f"INSERT INTO schema_migrations (filename) VALUES ('{migration.name}');\nCOMMIT;"
                )
                continue
            if migration.name in {
                "021_person_information_sqlite.sql",
                "025_flow_request_import_sync_sqlite.sql",
                "032_analysis_snapshot_result_sqlite.sql",
                "033_analysis_refresh_error_sqlite.sql",
                "034_special_fund_evidence_fields_sqlite.sql",
                "035_entity_relation_period_sqlite.sql",
                "036_account_ownership_evidence_period_sqlite.sql",
            }:
                # ALTER TABLE 在部分 SQLite 版本中无法声明 IF NOT EXISTS。
                # 按语句执行并忽略已存在列，确保桌面应用升级中断后可以安全重试。
                for statement in (item.strip() for item in script.split(";") if item.strip()):
                    try:
                        conn.execute(statement)
                    except sqlite3.OperationalError as exc:
                        if "duplicate column name" not in str(exc).lower():
                            raise
            else:
                conn.executescript(script)
            conn.execute("INSERT INTO schema_migrations (filename) VALUES (?)", (migration.name,))


def rows_to_dicts(rows: Iterable[sqlite3.Row]) -> list[dict]:
    return [dict(row) for row in rows]
