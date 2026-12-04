"""变量仓储：新版表结构。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from .. import engine
from .base import Conn, resolve_device_code, resolve_device_id, rows_to_dicts, with_read_conn

v = engine.variables
lg = engine.variable_logs


def list_variables(conn: Conn | None = None, prefix: str = "") -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_variables(c, prefix)
    stmt = select(v)
    if prefix:
        escaped = prefix.replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_") + "%"
        stmt = stmt.where(v.c.name.like(escaped, escape="\\"))
    stmt = stmt.order_by(v.c.id)
    rows = rows_to_dicts(conn.execute(stmt).fetchall())
    for row in rows:
        row["last_device"] = resolve_device_code(conn, row["last_device_id"]) if row.get("last_device_id") else ""
    return rows


def get_variable_row(conn: Conn, name: str) -> Any | None:
    return conn.execute(select(v).where(v.c.name == name)).fetchone()


def public_row(conn: Conn, row: Any | None) -> Any | None:
    """把变量行中的内部设备 ID 转成对外设备编号，供 API 返回。"""
    if row is None:
        return None
    data = dict(row._mapping) if hasattr(row, "_mapping") else dict(row)
    if data.get("last_device_id"):
        data["last_device"] = resolve_device_code(conn, data["last_device_id"])
    return data


def exists(conn: Conn, name: str) -> bool:
    return get_variable_row(conn, name) is not None


def _device_id(conn: Conn, device: str | None) -> int | None:
    if not device:
        return None
    try:
        return resolve_device_id(conn, device)[0]
    except KeyError:
        return None


def insert_variable(conn: Conn, *, name: str, type_name: str, stored: str, now: str) -> None:
    conn.execute(v.insert().values(name=name, type=type_name, value=stored, last_device_id=None, updated_at=now))


def update_variable(conn: Conn, *, name: str, stored: str, device_id: str, now: str) -> None:
    conn.execute(v.update().where(v.c.name == name).values(
        value=stored, last_device_id=_device_id(conn, device_id), updated_at=now
    ))


def delete_variable(conn: Conn, name: str) -> None:
    conn.execute(v.delete().where(v.c.name == name))


def rename_variable(conn: Conn, old_name: str, new_name: str) -> None:
    conn.execute(v.update().where(v.c.name == old_name).values(name=new_name))


def update_variable_def(conn: Conn, *, name: str, type_name: str, stored: str, now: str) -> None:
    conn.execute(v.update().where(v.c.name == name).values(type=type_name, value=stored, updated_at=now))


def insert_log(conn: Conn, *, name: str, action: str, device_id: str, value, now: str) -> None:
    variable = get_variable_row(conn, name)
    if variable is None:
        return
    device = str(device_id or "")
    internal_device_id = _device_id(conn, device)
    conn.execute(lg.insert().values(
        variable_id=int(dict(variable._mapping)["id"]) if hasattr(variable, "_mapping") else int(variable["id"]),
        value=None if value is None else str(value),
        device_id=internal_device_id,
        action=action,
        created_at=now,
    ))


def list_logs(conn: Conn | None = None, *, action: str | None = None, limit: int = 30) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_logs(c, action=action, limit=limit)
    stmt = select(lg)
    if action:
        stmt = stmt.where(lg.c.action == action)
    stmt = stmt.order_by(lg.c.id.desc()).limit(limit)
    rows = rows_to_dicts(conn.execute(stmt).fetchall())
    names = {row["id"]: row["name"] for row in list_variables(conn)}
    for row in rows:
        row["name"] = names.get(row.get("variable_id"), "")
        row["device_id"] = resolve_device_code(conn, row["device_id"]) if row.get("device_id") else ""
        row["logged_at"] = row.get("created_at") or ""
    return rows
