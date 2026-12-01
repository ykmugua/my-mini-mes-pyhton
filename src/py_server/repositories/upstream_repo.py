"""upstream_devices 的 SQL（唯一写 SQL 处）。"""

from __future__ import annotations

from sqlalchemy import delete, select

from .. import engine
from .base import Conn, rows_to_dicts, with_read_conn, with_report_read_conn

u = engine.upstream_devices


def list_rules(conn: Conn | None = None) -> list[dict]:
    """列出rules。"""
    if conn is None:
        with with_read_conn() as c:
            return list_rules(c)
    stmt = select(u).order_by(u.c.device_id, u.c.upstream_device_id)
    return rows_to_dicts(conn.execute(stmt).fetchall())


def replace_rules(conn: Conn, cleaned: list[dict]) -> None:
    """替换rules。"""
    conn.execute(delete(u))
    if cleaned:
        conn.execute(u.insert(), cleaned)


def upstream_devices(conn: Conn, product: str, device_id: str) -> list[str]:
    """执行 upstream_devices。"""
    stmt = (
        select(u.c.upstream_device_id)
        .where(u.c.device_id == device_id, (u.c.product == product) | (u.c.product == ""))
        .order_by(u.c.upstream_device_id)
    )
    seen: set[str] = set()
    result: list[str] = []
    for row in conn.execute(stmt).fetchall():
        upstream = str(row[0])
        if upstream not in seen:
            seen.add(upstream)
            result.append(upstream)
    return result


def has_trusted_pass(conn: Conn, *, workpiece: str, device_id: str, product: str) -> bool:
    """检查前道设备是否已有 PASS 测试记录。"""
    from . import report_details_store
    with with_report_read_conn() as report_conn:
        records = report_details_store.list_records(
            barcode=workpiece, station=device_id, result="PASS", limit=1, conn=report_conn
        )
        return any(str(r.get("ComponentCode") or "") == product for r in records)


def list_devices(conn: Conn | None = None) -> list[str]:
    """列出devices。"""
    if conn is None:
        with with_read_conn() as c:
            return list_devices(c)
    from sqlalchemy import union_all

    q1 = select(engine.program_bindings.c.device_id)
    q3 = select(u.c.device_id)
    q4 = select(u.c.upstream_device_id)
    from sqlalchemy import text
    stmt = union_all(q1, q3, q4).order_by(text('1'))
    devices = {str(row[0]) for row in conn.execute(stmt).fetchall()}
    from . import report_details_store
    devices.update(
        str(row.get("Station") or "")
        for row in report_details_store.list_records(limit=10000)
        if row.get("Station")
    )
    return sorted(devices)
