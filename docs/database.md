# 数据库设计

MVP 使用 SQLite 保存配置、项目、日志和复核任务；DuckDB 保存流水和分析结果。

## SQLite

- users
- projects
- project_people
- project_companies
- project_accounts
- source_files
- template_fingerprints
- template_learning_records
- review_tasks
- operation_logs

## DuckDB

- transactions
- transaction_validation_results
- account_statistics
- counterparty_statistics
- risk_clues
- graph_nodes
- graph_edges
- nlp_import_batches
- entity_resolution_candidates

完整建表语句位于 `apps/backend/migrations/001_init_sqlite.sql` 和 `apps/backend/migrations/002_init_duckdb.sql`。

