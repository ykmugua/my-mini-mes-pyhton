"""把指定资源表从软删除迁移回物理删除。"""

from __future__ import annotations

from sqlalchemy import text

from .base import Conn, with_conn

TABLE_SQL = {
    "users": """
        CREATE TABLE users_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            display_name TEXT NOT NULL DEFAULT '',
            enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT '',
            CHECK (role IN ('admin','engineer','operator','guest')),
            CHECK (enabled IN (0, 1))
        )
    """,
    "variables": """
        CREATE TABLE variables_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key1 TEXT NOT NULL,
            key2 TEXT NOT NULL DEFAULT '',
            key3 TEXT NOT NULL DEFAULT '',
            value_json TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT '',
            UNIQUE(key1, key2, key3)
        )
    """,
}


def rebuild_without_deleted(*, conn: Conn | None = None) -> int:
    """重建 users / variables，删除 deleted 列和 deleted=1 数据。"""
    def _run(active: Conn) -> int:
        changed = 0
        for table, create_sql in TABLE_SQL.items():
            exists = active.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name=:name"),
                {"name": table},
            ).fetchone()
            if exists is None:
                continue
            cols = {str(row[1]) for row in active.execute(text(f"PRAGMA table_info({table})")).fetchall()}
            if "deleted" not in cols:
                continue
            columns = [c for c in cols if c != "deleted"]
            column_list = ", ".join(columns)
            active.execute(text(create_sql))
            active.execute(text(
                f"INSERT INTO {table}_new ({column_list}) SELECT {column_list} FROM {table} WHERE deleted = 0"
            ))
            active.execute(text(f"DROP TABLE {table}"))
            active.execute(text(f"ALTER TABLE {table}_new RENAME TO {table}"))
            changed += 1
        dashboard_cols = {
            str(row[1])
            for row in active.execute(text("PRAGMA table_info(dashboard_devices)")).fetchall()
        } if active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='dashboard_devices'")
        ).fetchone() is not None else set()
        if "deleted" in dashboard_cols:
            active.execute(text("""
                CREATE TABLE dashboard_devices_new (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    step_no TEXT,
                    step_name TEXT,
                    enable INTEGER NOT NULL DEFAULT 1,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL DEFAULT '',
                    CHECK (enable IN (0, 1))
                )
            """))
            active.execute(text("""
                INSERT INTO dashboard_devices_new
                    (id, device_id, name, step_no, step_name, enable, sort_order, created_at, updated_at)
                SELECT id, device_id, name, step_no, step_name, enable, sort_order, created_at, updated_at
                FROM dashboard_devices WHERE deleted = 0
            """))
            active.execute(text("DROP TABLE dashboard_devices"))
            active.execute(text("ALTER TABLE dashboard_devices_new RENAME TO dashboard_devices"))
            changed += 1
        return changed

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)
