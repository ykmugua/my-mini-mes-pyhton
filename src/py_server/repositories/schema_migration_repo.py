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


def ensure_program_fields(*, conn: Conn | None = None) -> bool:
    """把程序主表业务编号改为 program_code，并补齐版本表 manifest_hash/列顺序。"""
    def _run(active: Conn) -> bool:
        exists = active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='program_versions'")
        ).fetchone()
        if exists is None:
            return False
        rows = active.execute(text("PRAGMA table_info(program_versions)")).fetchall()
        cols = [str(row[1]) for row in rows]
        db_cols = list(cols)
        program_rows = active.execute(text("PRAGMA table_info(programs)")).fetchall()
        program_cols = [str(row[1]) for row in program_rows]
        if "program_id" in program_cols and "program_code" not in program_cols:
            active.execute(text("ALTER TABLE programs RENAME COLUMN program_id TO program_code"))
        active.execute(text("PRAGMA foreign_keys=OFF"))
        try:
            active.execute(text(
                "UPDATE program_versions SET program_id = (SELECT programs.id FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT)) "
                "WHERE EXISTS (SELECT 1 FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT))"
            ))
        finally:
            active.execute(text("PRAGMA foreign_keys=ON"))
        added = False
        if "manifest_hash" not in cols:
            active.execute(text("ALTER TABLE program_versions ADD COLUMN manifest_hash TEXT"))
            cols.append("manifest_hash")
            added = True
        if "program_code" in cols:
            cols.remove("program_code")
        desired = [
            "id", "program_id", "program_version", "manifest_hash",
            "version_description", "download_url", "sha256", "enabled",
            "created_at", "deleted",
        ]
        types = {str(row[1]): str(row[2]).upper() for row in rows}
        if db_cols == desired and types.get("program_id") == "INTEGER":
            return added
        values_changed = active.execute(text("SELECT 1 FROM program_versions WHERE CAST(program_id AS TEXT) != CAST((SELECT programs.id FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT)) AS TEXT) LIMIT 1")).fetchone()
        if values_changed is not None:
            active.execute(text("UPDATE program_versions SET program_id = (SELECT programs.id FROM programs WHERE programs.program_code = CAST(program_versions.program_id AS TEXT))"))
        ordered = list(desired)
        active.execute(text("PRAGMA foreign_keys=OFF"))
        try:
            active.execute(text("ALTER TABLE program_versions RENAME TO program_versions_old_order"))
            col_sql = []
            for col in ordered:
                if col == "program_id":
                    col_sql.append("program_id INTEGER NOT NULL")
                elif col == "id":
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
            col_sql.append("FOREIGN KEY(program_id) REFERENCES programs(id)")
            active.execute(text(f"CREATE TABLE program_versions ({', '.join(col_sql)})"))
            active.execute(text(
                f"INSERT INTO program_versions ({', '.join(ordered)}) "
                f"SELECT {', '.join(ordered)} FROM program_versions_old_order"
            ))
            active.execute(text("DROP TABLE program_versions_old_order"))
        except Exception:
            raise
        finally:
            active.execute(text("PRAGMA foreign_keys=ON"))
        return True

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)

def ensure_process_step_resource_fields(*, conn: Conn | None = None) -> bool:
    """按新版结构重建 process_step_resources，不做旧程序字段兼容。"""
    def _run(active: Conn) -> bool:
        exists = active.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='process_step_resources'")
        ).fetchone()
        if exists is None:
            return False
        cols = [str(row[1]) for row in active.execute(text("PRAGMA table_info(process_step_resources)")).fetchall()]
        desired = [
            "id", "route_step_id", "program_code", "program_version",
            "program_plan_name", "device_models_json", "tray_models_json",
            "needle_bed_models_json", "remark", "deleted",
        ]
        if cols == desired:
            return False
        active.execute(text("PRAGMA foreign_keys=OFF"))
        try:
            active.execute(text("ALTER TABLE process_step_resources RENAME TO process_step_resources_old"))
            active.execute(text("""
                CREATE TABLE process_step_resources (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    route_step_id INTEGER NOT NULL UNIQUE,
                    program_code TEXT NOT NULL DEFAULT '',
                    program_version TEXT NOT NULL DEFAULT '',
                    program_plan_name TEXT NOT NULL DEFAULT '',
                    device_models_json TEXT,
                    tray_models_json TEXT,
                    needle_bed_models_json TEXT,
                    remark TEXT NOT NULL DEFAULT '',
                    deleted INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY(route_step_id) REFERENCES process_routes(id)
                )
            """))
            active.execute(text("""
                INSERT INTO process_step_resources (
                    id, route_step_id, program_code, program_version, program_plan_name,
                    device_models_json, tray_models_json, needle_bed_models_json, remark, deleted
                )
                SELECT id, route_step_id, '', '', '', device_models_json, tray_models_json,
                       needle_bed_models_json, COALESCE(remark, ''), COALESCE(deleted, 0)
                FROM process_step_resources_old
            """))
            active.execute(text("DROP TABLE process_step_resources_old"))
        finally:
            active.execute(text("PRAGMA foreign_keys=ON"))
        return True

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)
