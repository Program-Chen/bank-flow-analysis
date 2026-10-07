#!/usr/bin/env python3
"""Build an empty public seed, or an explicitly authorized private project seed."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
from pathlib import Path

import duckdb


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-id", help="仅限私下测试，必须同时指定 --include-user-data")
    parser.add_argument("--include-user-data", action="store_true", help="明确允许复制私人测试项目，禁止公开分发")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--force", action="store_true")
    return parser.parse_args()


def filtered_sqlite(source: Path, destination: Path, project_id: str) -> dict:
    source_conn = sqlite3.connect(source)
    destination_conn = sqlite3.connect(destination)
    source_conn.backup(destination_conn)
    source_conn.close()
    destination_conn.row_factory = sqlite3.Row
    destination_conn.execute("PRAGMA foreign_keys = OFF")

    project = destination_conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not project:
        raise RuntimeError(f"项目不存在：{project_id}")

    tables = [row[0] for row in destination_conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )]
    for table in tables:
        columns = {row[1] for row in destination_conn.execute(f'PRAGMA table_info("{table}")')}
        if table in {"users", "app_settings", "operation_logs"}:
            destination_conn.execute(f'DELETE FROM "{table}"')
        elif table == "projects":
            destination_conn.execute("DELETE FROM projects WHERE id != ?", (project_id,))
        elif "project_id" in columns:
            destination_conn.execute(
                f'DELETE FROM "{table}" WHERE project_id IS NOT NULL AND project_id != ?',
                (project_id,),
            )

    if "entity_merge_reference_notes" in tables and "entity_merge_history" in tables:
        destination_conn.execute(
            "DELETE FROM entity_merge_reference_notes WHERE merge_history_id NOT IN (SELECT id FROM entity_merge_history)"
        )
    if "background_tasks" in tables:
        destination_conn.execute(
            """UPDATE background_tasks SET status = 'failed', message = '应用打包时结束未完成任务',
               finished_at = CURRENT_TIMESTAMP WHERE status IN ('pending', 'running')"""
        )
    paths = destination_conn.execute("SELECT id, stored_path FROM source_files").fetchall()
    destination_conn.executemany(
        "UPDATE source_files SET stored_path = ? WHERE id = ?",
        [(Path(row["stored_path"] or "").name, row["id"]) for row in paths],
    )
    file_count = destination_conn.execute("SELECT COUNT(*) FROM source_files WHERE project_id = ?", (project_id,)).fetchone()[0]
    destination_conn.commit()
    destination_conn.execute("VACUUM")
    destination_conn.close()
    return {"project_name": project[1], "project_code": project[2], "source_file_count": file_count}


def filtered_duckdb(source: Path, destination: Path, project_id: str) -> dict:
    source_conn = duckdb.connect(str(source), read_only=True)
    table_rows = source_conn.execute(
        "SELECT table_name, sql FROM duckdb_tables() WHERE database_name = current_database() ORDER BY table_name"
    ).fetchall()
    source_conn.close()

    destination_conn = duckdb.connect(str(destination))
    escaped_source = str(source.resolve()).replace("'", "''")
    destination_conn.execute(f"ATTACH '{escaped_source}' AS source_db (READ_ONLY)")
    counts: dict[str, int] = {}
    for table_name, create_sql in table_rows:
        destination_conn.execute(create_sql)
        columns = {
            row[0]
            for row in destination_conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_schema = 'main' AND table_name = ?",
                [table_name],
            ).fetchall()
        }
        if "project_id" in columns:
            destination_conn.execute(
                f'INSERT INTO main."{table_name}" SELECT * FROM source_db.main."{table_name}" WHERE project_id = ?',
                [project_id],
            )
        else:
            destination_conn.execute(f'INSERT INTO main."{table_name}" SELECT * FROM source_db.main."{table_name}"')
        counts[table_name] = destination_conn.execute(f'SELECT COUNT(*) FROM main."{table_name}"').fetchone()[0]
    destination_conn.execute("DETACH source_db")
    destination_conn.execute("CHECKPOINT")
    destination_conn.close()
    return counts


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    args = parse_args()
    root = args.root.resolve()
    output = (args.output or root / "build/windows/package-resources/seed_data").resolve()
    if output == root or output == root / "data" or root.is_relative_to(output):
        raise RuntimeError("输出目录不能覆盖源码或现有运行数据")
    if args.project_id and not args.include_user_data:
        raise RuntimeError("默认只生成空白数据；私人项目复制必须显式指定 --include-user-data，且不能公开分发")
    if output.exists():
        if not args.force:
            raise RuntimeError(f"输出目录已存在：{output}，使用 --force 重建")
        shutil.rmtree(output)
    data_output = output / "data"
    data_output.mkdir(parents=True)

    if args.project_id:
        metadata = filtered_sqlite(root / "data/app.sqlite", data_output / "app.sqlite", args.project_id)
        duckdb_counts = filtered_duckdb(root / "data/analysis.duckdb", data_output / "analysis.duckdb", args.project_id)
        source_raw = root / "data/raw_files" / args.project_id
        target_raw = data_output / "raw_files" / args.project_id
        shutil.copytree(source_raw, target_raw, copy_function=shutil.copy2)
    else:
        os.environ["BANK_FLOW_ROOT_DIR"] = str(output)
        sys.path.insert(0, str(root / "apps/backend"))
        from app.core.config import settings
        from app.db.sqlite import run_sqlite_migrations
        from app.db.duckdb import run_duckdb_migrations
        settings.root_dir = output
        run_sqlite_migrations()
        run_duckdb_migrations()
        metadata = {"project_name": None, "project_code": None, "source_file_count": 0}
        with duckdb.connect(str(data_output / "analysis.duckdb"), read_only=True) as connection:
            duckdb_counts = {table: connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                             for (table,) in connection.execute("SHOW TABLES").fetchall()}
        target_raw = data_output / "raw_files"
        target_raw.mkdir(exist_ok=True)
    (data_output / "exports").mkdir(exist_ok=True)
    (data_output / "logs").mkdir(exist_ok=True)
    (data_output / "ocr").mkdir(exist_ok=True)

    raw_files = [path for path in target_raw.rglob("*") if path.is_file()]
    manifest = {
        "format_version": 1,
        "contains_user_data": bool(args.project_id),
        "seed_type": "PRIVATE_PROJECT" if args.project_id else "EMPTY_PUBLIC",
        "project_id": args.project_id,
        **metadata,
        "transaction_count": duckdb_counts.get("transactions", 0),
        "duckdb_table_counts": duckdb_counts,
        "raw_file_count": len(raw_files),
        "raw_file_bytes": sum(path.stat().st_size for path in raw_files),
        "app_sqlite_sha256": sha256(data_output / "app.sqlite"),
        "analysis_duckdb_sha256": sha256(data_output / "analysis.duckdb"),
        "notice": "包含私人项目，禁止公开传播。" if args.project_id else "空白初始化，不包含用户项目、银行流水或凭据。",
    }
    (output / "seed-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
