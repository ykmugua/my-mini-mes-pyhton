"""轻量 schema 迁移：为旧库补丁软删除字段。"""

from __future__ import annotations

from sqlalchemy import text

from .. import engine as eg
from .base import Conn, with_conn

SOFT_DELETE_TABLES = (
    "components", "processes", "steps", "process_routes",
    "devices", "trays", "needle_beds", "programs", "program_versions",
    "process_step_resources", "upstream_devices",
)


def ensure_deleted_columns(*, conn: Conn | None = None) -> int:
    """为旧库补齐 deleted 字段；返回新增列数量。"""
    def _run(active: Conn) -> int:
        added = 0
        for table in SOFT_DELETE_TABLES:
            exists = active.execute(
                text("SELECT name FROM sqlite_master WHERE type='table' AND name=:name"),
                {"name": table},
            ).fetchone()
            if exists is None:
                continue
            columns = {
                str(row[1])
                for row in active.execute(text(f"PRAGMA table_info({table})")).fetchall()
            }
            if "deleted" not in columns:
                active.execute(text(f"ALTER TABLE {table} ADD COLUMN deleted INTEGER NOT NULL DEFAULT 0"))
                added += 1
        return added

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)


def ensure_program_manifest_hash(*, conn: Conn | None = None) -> bool:
    """为旧库 program_versions 补 manifest_hash 列，并按新设计调整列顺序。"""
    def _run(active: Conn) -> bool:
        exists = active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='program_versions'")
        ).fetchone()
        if exists is None:
            return False
        rows = active.execute(text("PRAGMA table_info(program_versions)")).fetchall()
        cols = [str(row[1]) for row in rows]
        added = False
        if "manifest_hash" not in cols:
            active.execute(text("ALTER TABLE program_versions ADD COLUMN manifest_hash TEXT"))
            cols.append("manifest_hash")
            added = True
        desired = [
            "id", "program_id", "program_version", "manifest_hash",
            "version_description", "download_url", "sha256", "enabled",
            "created_at", "deleted",
        ]
        if cols == desired:
            return added
        remaining = [col for col in cols if col not in desired]
        ordered = desired + remaining
        active.execute(text("PRAGMA foreign_keys=OFF"))
        try:
            active.execute(text("BEGIN"))
            active.execute(text("ALTER TABLE program_versions RENAME TO program_versions_old_order"))
            col_sql = []
            for col in ordered:
                if col == "id":
                    col_sql.append("id INTEGER PRIMARY KEY AUTOINCREMENT")
                elif col == "program_version":
                    col_sql.append("program_version TEXT NOT NULL")
                elif col == "enabled":
                    col_sql.append("enabled INTEGER NOT NULL DEFAULT 1")
                elif col == "created_at":
                    col_sql.append("created_at TEXT NOT NULL DEFAULT ''")
                elif col == "deleted":
                    col_sql.append("deleted INTEGER NOT NULL DEFAULT 0")
                else:
                    col_sql.append(f"{col} TEXT")
            col_sql.append("UNIQUE(program_id, program_version)")
            col_sql.append("FOREIGN KEY(program_id) REFERENCES programs(program_id)")
            active.execute(text(f"CREATE TABLE program_versions ({', '.join(col_sql)})"))
            active.execute(text(
                f"INSERT INTO program_versions ({', '.join(ordered)}) "
                f"SELECT {', '.join(ordered)} FROM program_versions_old_order"
            ))
            active.execute(text("DROP TABLE program_versions_old_order"))
            active.execute(text("COMMIT"))
        except Exception:
            active.execute(text("ROLLBACK"))
            raise
        finally:
            active.execute(text("PRAGMA foreign_keys=ON"))
        return True

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)