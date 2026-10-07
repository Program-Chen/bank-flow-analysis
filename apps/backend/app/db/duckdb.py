from contextlib import contextmanager
from pathlib import Path
from threading import RLock

from app.core.config import settings, ensure_data_dirs

_duckdb_lock = RLock()


def _configure_connection(conn) -> None:
    # 桌面应用不能让一次全量统计占满整机内存。超过上限时由 DuckDB 写入本地临时目录。
    memory_limit = settings.duckdb_memory_limit.upper()
    if not memory_limit[:-2].isdigit() or memory_limit[-2:] not in {"MB", "GB"}:
        memory_limit = "2GB"
    temp_path = str(settings.duckdb_temp_dir).replace("'", "''")
    conn.execute("SET TimeZone='UTC'")
    conn.execute(f"SET memory_limit='{memory_limit}'")
    conn.execute(f"SET threads={settings.duckdb_threads}")
    conn.execute(f"SET temp_directory='{temp_path}'")
    conn.execute("SET preserve_insertion_order=false")


@contextmanager
def get_duckdb_connection(*, transaction: bool = False):
    import duckdb

    # DuckDB 是单文件嵌入式数据库。页面并发触发补充字段和分析查询时，
    # 串行化连接生命周期可避免 schema 变更与查询互相冲突。RLock 允许同一线程内嵌套服务调用。
    with _duckdb_lock:
        ensure_data_dirs()
        conn = duckdb.connect(str(settings.duckdb_path))
        try:
            _configure_connection(conn)
            if transaction:
                conn.execute("BEGIN TRANSACTION")
            try:
                yield conn
                if transaction:
                    conn.execute("COMMIT")
            except BaseException:
                if transaction:
                    conn.execute("ROLLBACK")
                raise
        finally:
            conn.close()


def run_duckdb_migrations() -> None:
    try:
        import duckdb
    except ImportError:
        return

    ensure_data_dirs()
    migration_dir = Path(__file__).resolve().parents[2] / "migrations"
    migration_files = sorted(migration_dir.glob("*_duckdb.sql"))
    with _duckdb_lock:
        with duckdb.connect(str(settings.duckdb_path)) as conn:
            _configure_connection(conn)
            for migration in migration_files:
                conn.execute(migration.read_text(encoding="utf-8"))
