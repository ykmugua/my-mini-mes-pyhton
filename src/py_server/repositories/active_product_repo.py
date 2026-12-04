"""当前在制工件仓储：新版 flow_active_components。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select

from .. import engine as eg
from .base import Conn, resolve_device_id, resolve_device_code, rows_to_dicts, with_conn, with_read_conn



def resolve_tray_id(conn: Conn, traycode: str) -> int | None:
    row = conn.execute(select(eg.trays.c.id).where(eg.trays.c.traycode == traycode)).fetchone()
    return int(row[0]) if row is not None else None

def _wp_id(conn: Conn, barcode: str) -> int | None:
    row = conn.execute(select(eg.flow_workpieces.c.id).where(eg.flow_workpieces.c.barcode == barcode)).fetchone()
    return int(row[0]) if row is not None else None


def upsert(row: dict[str, Any], *, conn: Conn | None = None) -> None:
    def _upsert(active: Conn) -> None:
        barcode = str(row.get("barcode") or "")
        if not barcode:
            return
        workpiece_id = _wp_id(active, barcode)
        if workpiece_id is None:
            return
        existing = active.execute(
            select(eg.flow_active_components).where(eg.flow_active_components.c.workpiece_id == workpiece_id)
        ).fetchone()
        raw_value = row.get("traycode") if row.get("traycode") is not None else row.get("tray_code")
        raw_tray = str(raw_value or "").strip().casefold()
        tray_code = None if raw_tray in {"", "/", "no traycode"} else str(raw_value).strip()
        slot_raw = str(row.get("tray_slot") or "").strip()
        slot = int(slot_raw) if slot_raw.isdigit() and int(slot_raw) > 0 else None
        if tray_code is None:
            slot = None
        device_code = str(row.get("last_report_device") or "").strip() or None
        from .flow_store import SYSTEM_ACTIONS
        if device_code and device_code in SYSTEM_ACTIONS:
            device_code = None
        try:
            current_device_id = resolve_device_id(active, device_code)[0] if device_code else None
        except KeyError:
            current_device_id = None
        values = {
            "workpiece_id": workpiece_id,
            "current_device_id": current_device_id,
            "current_device_code": device_code,
            "tray_id": resolve_tray_id(active, tray_code) if tray_code else None,
            "traycode": tray_code,
            "tray_slot": slot,
            "updated_at": row.get("updated_at") or "",
        }
        if existing is None:
            values["created_at"] = values["updated_at"]
            active.execute(eg.flow_active_components.insert().values(**values))
        else:
            active.execute(eg.flow_active_components.update()
                           .where(eg.flow_active_components.c.workpiece_id == workpiece_id)
                           .values(**{k: v for k, v in values.items() if k != "workpiece_id"}))
    if conn is not None:
        _upsert(conn)
        return
    with with_conn() as own:
        _upsert(own)


def list_active(*, barcode: str | None = None, traycode: str | None = None,
                conn: Conn | None = None) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        wp_ids = {row["id"]: row for row in rows_to_dicts(active.execute(select(eg.flow_workpieces)).fetchall())}
        overviews = {
            row["workpiece_id"]: row
            for row in rows_to_dicts(active.execute(select(eg.flow_product_overview)).fetchall())
        }
        stmt = select(eg.flow_active_components)
        rows = rows_to_dicts(active.execute(stmt).fetchall())
        result = []
        for row in rows:
            wp = wp_ids.get(row.get("workpiece_id"), {})
            overview = overviews.get(row.get("workpiece_id"), {})
            item = {
                "barcode": wp.get("barcode") or "",
                "componentcode": wp.get("component_code") or "",
                "process_code": overview.get("process_code") or "",
                "traycode": row.get("traycode") or "/",
                "tray_slot": str(row.get("tray_slot") or ""),
                "board_status": "lock" if wp.get("is_locked") else "normal",
                "current_step": overview.get("current_step") or "",
                "next_step": overview.get("next_step") or "",
                "last_report_device": resolve_device_code(active, row.get("current_device_id")) if row.get("current_device_id") else "",
                "last_report_note": overview.get("last_event_note") or "",
                "created_at": row.get("created_at") or "",
                "updated_at": row.get("updated_at") or "",
            }
            if barcode and barcode not in item["barcode"]:
                continue
            if traycode and item["traycode"] != traycode:
                continue
            result.append(item)
        return result
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def get_active(barcode: str, *, conn: Conn | None = None) -> dict | None:
    rows = list_active(barcode=barcode, conn=conn)
    return rows[0] if rows else None


def delete_barcodes(barcodes: list[str], *, conn: Conn | None = None) -> int:
    def _delete(active: Conn) -> int:
        count = 0
        for barcode in barcodes:
            workpiece_id = _wp_id(active, barcode)
            if workpiece_id is None:
                continue
            result = active.execute(eg.flow_active_components.delete().where(eg.flow_active_components.c.workpiece_id == workpiece_id))
            count += int(result.rowcount or 0)
        return count
    if conn is not None:
        return _delete(conn)
    with with_conn() as own:
        return _delete(own)


def delete_tray(traycode: str, *, conn: Conn | None = None) -> list[dict]:
    rows = [row for row in list_active(conn=conn) if row["traycode"] == traycode]
    delete_barcodes([row["barcode"] for row in rows], conn=conn)
    return rows
