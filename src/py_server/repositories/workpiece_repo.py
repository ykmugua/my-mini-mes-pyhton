"""工件仓储：新版 flow_workpieces。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from .. import engine
from .base import Conn, resolve_device_code, rows_to_dicts, with_read_conn


def get_workpiece(conn: Conn, workpiece: str) -> Any | None:
    row = conn.execute(select(engine.flow_workpieces).where(engine.flow_workpieces.c.barcode == workpiece)).fetchone()
    if row is None:
        return None
    data = dict(row._mapping) if hasattr(row, "_mapping") else dict(row)
    data["product"] = data.get("component_code") or ""
    data["current_device"] = resolve_device_code(conn, data["lock_device_id"]) if data.get("lock_device_id") else ""
    data["status"] = data.get("workpiece_status") or "PENDING"
    return data


def public_workpiece(conn: Conn, workpiece: str) -> dict:
    row = get_workpiece(conn, workpiece)
    if row is None:
        return {"workpiece": workpiece, "exists": False, "locked": False, "status": "PENDING"}
    data = dict(row._mapping) if hasattr(row, "_mapping") else dict(row)
    data["workpiece"] = data.get("barcode") or workpiece
    data["product"] = data.get("component_code") or ""
    data["current_device"] = resolve_device_code(conn, data["lock_device_id"]) if data.get("lock_device_id") else ""
    data["status"] = data.get("workpiece_status") or "PENDING"
    data["exists"] = True
    data["locked"] = bool(data.get("is_locked"))
    return data


def insert_workpiece_ignore(conn: Conn, *, workpiece: str, product: str | None, now: str) -> None:
    from . import flow_store
    flow_store.get_or_create_workpiece(conn, workpiece, product or "", now)


def set_workpiece_product(conn: Conn, workpiece: str, product: str, now: str) -> None:
    conn.execute(engine.flow_workpieces.update()
                 .where(engine.flow_workpieces.c.barcode == workpiece)
                 .values(component_code=product, updated_at=now))


def lock_workpiece(conn: Conn, *, workpiece: str, device_id, reason: str, now: str) -> None:
    from . import flow_store
    flow_store.set_workpiece_status(conn, workpiece, status="FAIL", locked=True,
                                    lock_reason=reason, lock_device_id=device_id, now=now)


def fail_workpiece(conn: Conn, *, workpiece: str, device_id: str, reason: str, now: str) -> None:
    from . import flow_store
    flow_store.set_workpiece_status(conn, workpiece, status="FAIL", locked=True,
                                    lock_reason=reason, lock_device_id=device_id, now=now)


def pass_workpiece(conn: Conn, *, workpiece: str, device_id: str, now: str) -> None:
    from . import flow_store
    flow_store.set_workpiece_status(conn, workpiece, status="PASS", locked=False, now=now)


def list_locked(conn: Conn | None = None) -> list[dict]:
    from . import flow_store
    return flow_store.list_locked(conn=conn)


def unlock_workpiece_row(conn: Conn, *, workpiece: str, operator: str, reason: str, now: str) -> None:
    from . import flow_store
    flow_store.set_workpiece_status(conn, workpiece, status="FAIL", locked=False, now=now)
