#!/usr/bin/env python3
"""Verify an empty public package from its actual contents, not just its label."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

import duckdb


ROOT = Path(__file__).resolve().parents[1]
STATIC_MIGRATIONS = {
    "bank_identifier_entries": (
        "026_bank_identifier_library_sqlite.sql",
        "037_expand_card_bin_catalog_sqlite.sql",
    ),
    "legacy_special_fund_rule_mapping": ("028_legacy_special_fund_mapping_sqlite.sql",),
}


def validate_public_seed(seed: Path) -> dict:
    seed = seed.resolve()
    allowed = {"seed-manifest.json", "data/app.sqlite", "data/analysis.duckdb"}
    for path in seed.rglob("*"):
        if path.is_symlink() or (path.is_file() and path.relative_to(seed).as_posix() not in allowed):
            raise ValueError("公开模板包含额外文件或符号链接，请重新生成空白模板")
    manifest = json.loads((seed / "seed-manifest.json").read_text(encoding="utf-8"))
    if manifest.get("contains_user_data") is not False or manifest.get("seed_type") != "EMPTY_PUBLIC":
        raise ValueError("公开模板不能包含用户数据")
    for name, field in (("app.sqlite", "app_sqlite_sha256"), ("analysis.duckdb", "analysis_duckdb_sha256")):
        path = seed / "data" / name
        with path.open("rb") as handle:
            digest = hashlib.file_digest(handle, "sha256").hexdigest()
        if digest != manifest.get(field):
            raise ValueError("模板数据库校验不一致，请重新生成")
    sqlite_counts = {}
    with sqlite3.connect((seed / "data/app.sqlite").as_uri() + "?mode=ro", uri=True) as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for table in tables:
            quoted = '"' + table.replace('"', '""') + '"'
            count = conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
            sqlite_counts[table] = count
            if table in STATIC_MIGRATIONS:
                with sqlite3.connect(":memory:") as baseline:
                    for filename in STATIC_MIGRATIONS[table]:
                        migration = ROOT / "apps/backend/migrations" / filename
                        baseline.executescript(migration.read_text(encoding="utf-8"))
                    columns = [row[1] for row in baseline.execute(f"PRAGMA table_info({quoted})") if row[1] not in {"created_at", "updated_at", "last_seen_at"}]
                    names = ",".join('"' + name + '"' for name in columns)
                    actual = conn.execute(f"SELECT {names} FROM {quoted} ORDER BY 1").fetchall()
                    expected = baseline.execute(f"SELECT {names} FROM {quoted} ORDER BY 1").fetchall()
                    if actual != expected:
                        raise ValueError("模板参考库包含非默认内容，请重新生成")
            elif table == "schema_migrations":
                expected = {path.name for path in (ROOT / "apps/backend/migrations").glob("*_sqlite.sql")}
                if {row[0] for row in conn.execute("SELECT filename FROM schema_migrations")} != expected:
                    raise ValueError("模板数据库迁移版本不一致")
            elif count:
                raise ValueError(f"公开模板存在用户记录：{table}")
        if "projects" not in tables:
            raise ValueError("模板缺少项目表")
    with duckdb.connect(str(seed / "data/analysis.duckdb"), read_only=True) as conn:
        duckdb_counts = {}
        for (table,) in conn.execute("SHOW TABLES").fetchall():
            quoted = '"' + table.replace('"', '""') + '"'
            duckdb_counts[table] = conn.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
        if "transactions" not in duckdb_counts or any(duckdb_counts.values()):
            raise ValueError("公开模板交易库非空或缺少标准表")
    return {"contains_user_data": False, "sqlite_table_counts": sqlite_counts, "duckdb_table_counts": duckdb_counts}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("seed", type=Path)
    print(json.dumps(validate_public_seed(parser.parse_args().seed), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
