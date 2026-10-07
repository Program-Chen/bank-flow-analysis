from concurrent.futures import ThreadPoolExecutor

from app.core.config import settings
from app.db.duckdb import get_duckdb_connection


def test_concurrent_duckdb_reads_and_writes_are_serialized(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "root_dir", tmp_path)
    with get_duckdb_connection() as conn:
        conn.execute("CREATE TABLE concurrency_probe(id INTEGER PRIMARY KEY, value INTEGER)")
        conn.execute("INSERT INTO concurrency_probe VALUES (1, 0)")

    def work(index: int) -> int:
        with get_duckdb_connection() as conn:
            if index % 3 == 0:
                conn.execute("UPDATE concurrency_probe SET value = value + 1 WHERE id = 1")
            return conn.execute("SELECT value FROM concurrency_probe WHERE id = 1").fetchone()[0]

    with ThreadPoolExecutor(max_workers=12) as executor:
        results = list(executor.map(work, range(48)))

    with get_duckdb_connection() as conn:
        final_value = conn.execute("SELECT value FROM concurrency_probe WHERE id = 1").fetchone()[0]

    assert len(results) == 48
    assert final_value == 16
