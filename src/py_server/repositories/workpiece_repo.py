"""工件聚合的 SQL；测试结果读写统一由 TestRecord/TestRecordDetail 提供。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from .. import engine
from .base import (
    Conn,
    dialect_insert,
    rows_to_dicts,
    with_product_flow_read_conn,
    with_report_read_conn,
)

wp = engine.workpieces


def get_workpiece(conn: Conn, workpiece: str) -> Any | None:
    """获取workpiece。"""
    return conn.execute(select(wp).where(wp.c.workpiece == workpiece)).fetchone()


def delete_workpiece_if_no_tests(conn: Conn, workpiece: str) -> bool:
    """删除工件占位记录；该条码没有测试记录时执行。"""
    with with_report_read_conn() as report_conn:
        from . import report_details_store
        if report_details_store.has_barcode(report_conn, workpiece):
            return False
    result = conn.execute(wp.delete().where(wp.c.workpiece == workpiece))
    return bool(result.rowcount)


def public_workpiece(conn: Conn, workpiece: str) -> dict:
    """执行 public_workpiece。"""
    row = get_workpiece(conn, workpiece)
    if row is None:
        return {"workpiece": workpiece, "exists": False, "locked": False, "status": "PENDING"}
    data = dict(row)
    data["exists"] = True
    data["locked"] = bool(data.get("lock_reason"))
    return data


def insert_workpiece_ignore(conn: Conn, *, workpiece: str, product: str | None, now: str) -> None:
    """插入workpiece_ignore。"""
    stmt = (
        dialect_insert(wp)
        .values(workpiece=workpiece, product=product, status="PENDING", created_at=now, updated_at=now)
        .on_conflict_do_nothing(index_elements=["workpiece"])
    )
    conn.execute(stmt)


def set_workpiece_product(conn: Conn, workpiece: str, product: str, now: str) -> None:
    """设置workpiece_product。"""
    conn.execute(wp.update().where(wp.c.workpiece == workpiece).values(product=product, updated_at=now))


def lock_workpiece(conn: Conn, *, workpiece: str, device_id, reason: str, now: str) -> None:
    """锁定workpiece。"""
    conn.execute(
        wp.update()
        .where(
            wp.c.workpiece == workpiece,
            (wp.c.lock_reason.is_(None)) | (wp.c.lock_reason == ""),
        )
        .values(lock_reason=reason, locked_at=now, lock_device=device_id, updated_at=now)
    )


def fail_workpiece(conn: Conn, *, workpiece: str, device_id: str, reason: str, now: str) -> None:
    """标记失败workpiece。"""
    conn.execute(
        wp.update()
        .where(wp.c.workpiece == workpiece)
        .values(status="FAIL", current_device=device_id, lock_reason=reason,
                locked_at=now, lock_device=device_id, updated_at=now)
    )


def pass_workpiece(conn: Conn, *, workpiece: str, device_id: str, now: str) -> None:
    """标记通过workpiece。"""
    conn.execute(
        wp.update()
        .where(
            wp.c.workpiece == workpiece,
            (wp.c.lock_reason.is_(None)) | (wp.c.lock_reason == ""),
        )
        .values(status="PASS", current_device=device_id, updated_at=now)
    )


def list_locked(conn: Conn | None = None) -> list[dict]:
    """列出locked。"""
    if conn is None:
        with with_product_flow_read_conn() as c:
            return list_locked(c)
    stmt = (
        select(wp)
        .where(wp.c.lock_reason.is_not(None), wp.c.lock_reason != "")
        .order_by(wp.c.locked_at.desc())
    )
    return rows_to_dicts(conn.execute(stmt).fetchall())


def unlock_workpiece_row(conn: Conn, *, workpiece: str, operator: str, reason: str, now: str) -> None:
    """解锁workpiece_row。"""
    conn.execute(
        wp.update()
        .where(wp.c.workpiece == workpiece)
        .values(status="PENDING", lock_reason=None, locked_at=None, lock_device=None,
                unlock_by=operator, unlock_reason=reason, unlocked_at=now,
                manual_release_at=now, updated_at=now)
    )
