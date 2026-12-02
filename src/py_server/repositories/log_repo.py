"""解锁日志仓储：新版 flow_product_lock_logs。"""

from __future__ import annotations

from sqlalchemy import select

from .. import engine
from .base import Conn, rows_to_dicts, with_read_conn


def insert_unlock_log(conn: Conn, row: dict) -> None:
    from . import flow_store
    flow_store.append_lock_log(
        conn,
        barcode=row.get("workpiece") or "",
        action="UNLOCK",
        reason=row.get("reason") or "",
        operator=row.get("operator") or "",
        device_id=row.get("device_id"),
        occurred_at=row.get("unlocked_at"),
    )


def list_unlock_logs(conn: Conn | None = None, limit: int = 50) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        rows = rows_to_dicts(active.execute(
            select(engine.flow_product_lock_logs)
            .where(engine.flow_product_lock_logs.c.action == "UNLOCK")
            .order_by(engine.flow_product_lock_logs.c.id.desc())
            .limit(limit)
        ).fetchall())
        workpieces = {row["id"]: row for row in rows_to_dicts(active.execute(select(engine.flow_workpieces)).fetchall())}
        result = []
        for row in rows:
            wp = workpieces.get(row.get("workpiece_id"), {})
            result.append({
                **row,
                "workpiece": wp.get("barcode") or "",
                "operator": row.get("operator") or "",
                "reason": row.get("reason") or "",
                "device_id": row.get("device_id") or "",
                "lock_reason": row.get("reason") or "",
                "unlocked_at": row.get("occurred_at") or "",
            })
        return result
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)
