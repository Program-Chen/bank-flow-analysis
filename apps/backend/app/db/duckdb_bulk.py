from itertools import chain


def bulk_insert(conn, table: str, columns: list[str], rows: list[list], chunk_size: int = 500) -> None:
    if not rows:
        return
    row_placeholder = f"({', '.join('?' for _ in columns)})"
    column_sql = ", ".join(columns)
    for start in range(0, len(rows), chunk_size):
        chunk = rows[start:start + chunk_size]
        values_sql = ", ".join(row_placeholder for _ in chunk)
        conn.execute(
            f"INSERT INTO {table} ({column_sql}) VALUES {values_sql}",
            list(chain.from_iterable(chunk)),
        )


def bulk_update(
    conn,
    table: str,
    columns: list[str],
    key_columns: list[str],
    rows: list[list],
    *,
    assignments: dict[str, str] | None = None,
    chunk_size: int = 400,
) -> None:
    if not rows:
        return
    update_columns = [column for column in columns if column not in key_columns]
    assignment_sql = ", ".join(
        f"{column} = {(assignments or {}).get(column, f'u.{column}')}"
        for column in update_columns
    )
    join_sql = " AND ".join(f"t.{column} = u.{column}" for column in key_columns)
    alias_sql = ", ".join(columns)
    row_placeholder = f"({', '.join('?' for _ in columns)})"
    for start in range(0, len(rows), chunk_size):
        chunk = rows[start:start + chunk_size]
        values_sql = ", ".join(row_placeholder for _ in chunk)
        conn.execute(
            f"""UPDATE {table} AS t SET {assignment_sql}
                FROM (VALUES {values_sql}) AS u({alias_sql})
                WHERE {join_sql}""",
            list(chain.from_iterable(chunk)),
        )
