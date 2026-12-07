"""前道设备规则仓储：新版字段 component_code。"""

from __future__ import annotations

from sqlalchemy import delete, select

from .. import engine
from .base import Conn, resolve_device_id, rows_to_dicts, with_read_conn

u = engine.upstream_devices


def _as_dict(row) -> dict:
    mapping = getattr(row, "_mapping", None)
    return dict(mapping) if mapping is not None else dict(row)


def list_rules(conn: Conn | None = None) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        rows = rows_to_dicts(active.execute(select(u).where(u.c.deleted == 0).order_by(u.c.id)).fetchall())
        device_codes = {
            row["id"]: row["device_code"]
            for row in rows_to_dicts(active.execute(select(engine.devices)).fetchall())
        }
        for row in rows:
            row["product"] = row.get("component_code") or ""
            row["device_code"] = device_codes.get(row.get("device_id"), "")
            row["device_id"] = row["device_code"]
        return rows
    if conn is not None:
        return _query(conn)
    with with_read_conn() as c:
        return _query(c)


def replace_rules(conn: Conn, cleaned: list[dict]) -> None:
    keep: set[int] = set()
    for row in cleaned:
        try:
            device_id = resolve_device_id(conn, str(row.get("device_id") or ""))[0]
        except KeyError:
            continue
        existing = conn.execute(select(u.c.id).where(
            u.c.device_id == device_id,
            u.c.component_code == (row.get("product") or None),
            u.c.upstream_device_id == (row.get("upstream_device_id") or ""),
        )).fetchone()
        values = dict(
            component_code=row.get("product") or None,
            device_id=device_id,
            upstream_device_id=row.get("upstream_device_id"),
            remark=row.get("remark") or "",
            deleted=0,
        )
        if existing is None:
            conn.execute(u.insert().values(**values))
            inserted = conn.inserted_primary_key
            rule_id = int(inserted[0]) if inserted else 0
        else:
            rule_id = int(existing["id"])
            conn.execute(u.update().where(u.c.id == rule_id).values(**values))
        keep.add(rule_id)
    conn.execute(u.update().where(u.c.id.notin_(keep)).values(deleted=1))


def upstream_devices(conn: Conn, product: str, device_id: str) -> list[str]:
    rows = list_rules(conn)
    result: list[str] = []
    for row in rows:
        if str(row.get("device_id") or "") != device_id:
            continue
        rule_product = str(row.get("component_code") or "")
        if rule_product and rule_product != product:
            continue
        upstream = str(row.get("upstream_device_id") or "")
        if upstream and upstream not in result:
            result.append(upstream)
    return result


def has_trusted_pass(conn: Conn, *, workpiece: str, device_id: str, product: str) -> bool:
    from . import report_details_store
    records = report_details_store.list_records(barcode=workpiece, devicecode=device_id, result="PASS", limit=1, conn=conn)
    return bool(records)


def list_devices(conn: Conn | None = None) -> list[str]:
    def _query(active: Conn) -> list[str]:
        devices = {str(row[0]) for row in active.execute(select(engine.devices.c.device_code)).fetchall() if row[0]}
        for row in list_rules(active):
            if row.get("device_id"):
                devices.add(str(row["device_id"]))
            if row.get("upstream_device_id"):
                devices.add(str(row["upstream_device_id"]))
        return sorted(devices)
    if conn is not None:
        return _query(conn)
    with with_read_conn() as c:
        return _query(c)
