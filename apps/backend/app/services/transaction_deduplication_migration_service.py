import json
import gzip
import shutil
from datetime import datetime, timezone

from app.core.config import settings
from app.db.duckdb import get_duckdb_connection
from app.db.sqlite import get_sqlite_connection
from app.services.transaction_service import transaction_service


REPAIR_SETTING_KEY = "cross_file_transaction_deduplication_20260715_v1"


class TransactionDeduplicationMigrationService:
    """一次性整理升级前已经入库的跨文件重复流水。"""

    def run_once(self) -> dict:
        with get_sqlite_connection() as conn:
            marker = conn.execute(
                "SELECT setting_value_json FROM app_settings WHERE setting_key = ?",
                (REPAIR_SETTING_KEY,),
            ).fetchone()
        if marker:
            try:
                return {**json.loads(marker["setting_value_json"]), "status": "already_applied"}
            except (TypeError, json.JSONDecodeError):
                return {"status": "already_applied"}

        backup_files = self._backup_databases()
        with get_duckdb_connection() as conn:
            project_ids = [str(row[0]) for row in conn.execute(
                "SELECT DISTINCT project_id FROM transactions ORDER BY project_id"
            ).fetchall()]

        duplicate_count = 0
        affected_projects: list[str] = []
        for project_id in project_ids:
            result = transaction_service.reconcile_project_duplicates(project_id)
            if result["duplicate_count"]:
                duplicate_count += int(result["duplicate_count"])
                affected_projects.append(project_id)
                from app.services.analysis_refresh_service import analysis_refresh_service
                analysis_refresh_service.mark_changed(project_id, "升级整理跨渠道重复流水，保留一笔分析记录和全部来源证据")

        result = {
            "status": "applied",
            "duplicate_count": duplicate_count,
            "project_count": len(project_ids),
            "affected_project_count": len(affected_projects),
            "affected_project_ids": affected_projects,
            "backup_files": backup_files,
        }
        with get_sqlite_connection() as conn:
            conn.execute(
                """INSERT INTO app_settings(setting_key, setting_value_json, updated_at)
                   VALUES (?, ?, CURRENT_TIMESTAMP)
                   ON CONFLICT(setting_key) DO UPDATE SET
                       setting_value_json = excluded.setting_value_json,
                       updated_at = CURRENT_TIMESTAMP""",
                (REPAIR_SETTING_KEY, json.dumps(result, ensure_ascii=False)),
            )
        return result

    @staticmethod
    def _backup_databases() -> list[str]:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_dir = settings.data_dir / "backups" / f"before_cross_file_dedupe_{timestamp}"
        backup_dir.mkdir(parents=True, exist_ok=True)
        backups: list[str] = []
        for source in (settings.sqlite_path, settings.duckdb_path):
            if source.is_file():
                if source == settings.duckdb_path:
                    destination = backup_dir / f"{source.name}.gz"
                    # DuckDB 历史版本和空闲块可高度压缩，直接复制会让一次升级占用数 GB。
                    with source.open("rb") as source_file, gzip.open(destination, "wb", compresslevel=1) as target_file:
                        shutil.copyfileobj(source_file, target_file, length=4 * 1024 * 1024)
                else:
                    destination = backup_dir / source.name
                    shutil.copy2(source, destination)
                backups.append(str(destination))
        return backups


transaction_deduplication_migration_service = TransactionDeduplicationMigrationService()
