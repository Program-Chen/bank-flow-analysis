import pytest

from app.core.config import settings
from app.db.duckdb import run_duckdb_migrations
from app.db.sqlite import run_sqlite_migrations


@pytest.fixture(scope="session", autouse=True)
def isolated_test_database(tmp_path_factory):
    previous_root = settings.root_dir
    settings.root_dir = tmp_path_factory.mktemp("bank-flow-tests")
    run_sqlite_migrations()
    run_duckdb_migrations()
    try:
        yield
    finally:
        settings.root_dir = previous_root
