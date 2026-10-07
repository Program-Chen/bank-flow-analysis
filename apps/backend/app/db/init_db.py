import logging

from app.db.sqlite import run_sqlite_migrations
from app.db.duckdb import run_duckdb_migrations
from app.core.config import settings


logger = logging.getLogger(__name__)


def repair_moved_source_file_paths() -> None:
    """Repair absolute evidence paths after the desktop data bundle moves to another computer."""
    from pathlib import Path

    from app.db.sqlite import get_sqlite_connection

    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT id, project_id, stored_path FROM source_files").fetchall()
        updates = []
        for row in rows:
            current = Path(row["stored_path"] or "")
            if current.is_file():
                continue
            candidate = settings.raw_files_dir / row["project_id"] / current.name
            if candidate.is_file():
                updates.append((str(candidate.resolve()), row["id"]))
        if updates:
            conn.executemany("UPDATE source_files SET stored_path = ? WHERE id = ?", updates)


def repair_source_filenames() -> None:
    from app.utils.text import repair_mojibake_filename
    from app.db.sqlite import get_sqlite_connection

    with get_sqlite_connection() as conn:
        rows = conn.execute("SELECT id, original_filename FROM source_files").fetchall()
        updates = []
        for row in rows:
            repaired = repair_mojibake_filename(row["original_filename"])
            if repaired != row["original_filename"]:
                updates.append((repaired, row["id"]))
        if updates:
            conn.executemany("UPDATE source_files SET original_filename = ? WHERE id = ?", updates)


def init_databases() -> None:
    run_sqlite_migrations()
    run_duckdb_migrations()
    repair_moved_source_file_paths()
    repair_source_filenames()
    try:
        from app.services.data_repair_service import data_repair_service
        data_repair_service.run_once()
    except Exception:
        # 历史数据修复失败不应阻断用户打开软件，但要保留完整日志便于排查。
        logger.exception("历史流水标准字段修复失败")
    try:
        from app.services.log_service import sanitize_historical_operation_logs_once
        sanitize_historical_operation_logs_once()
    except Exception:
        # 审计日志脱敏可在下次启动继续重试，不影响用户打开本地系统。
        logger.exception("历史操作日志敏感信息脱敏失败")
    try:
        from app.services.bank_identifier_service import bank_identifier_service
        bank_identifier_service.cleanup_invalid_learned_entries()
        bank_identifier_service.bootstrap_from_existing_data()
    except Exception:
        # 识别库初始化失败时保留原有导入能力，并在日志中记录原因。
        logger.exception("银行账户识别库初始化失败")
    try:
        from app.services.transaction_deduplication_migration_service import transaction_deduplication_migration_service
        transaction_deduplication_migration_service.run_once()
    except Exception:
        # 整理前已自动备份；失败时保留原数据，下次启动继续尝试。
        logger.exception("历史跨渠道重复流水整理失败")
