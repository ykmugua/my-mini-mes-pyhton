"""测试数据看板监控设备配置仓储。"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import delete, select

from .. import db, engine as eg
from .base import Conn, rows_to_dicts, with_conn, with_read_conn


def _public(row) -> dict:
    """返回 UI 使用的看板设备配置。"""
    return {
        "device_id": row["device_id"],
        "name": row["name"],
        "step_no": row.get("step_no") or "",
        "step_name": row.get("step_name") or "",
        "enable": bool(row.get("enable", 1)),
        "sort_order": int(row.get("sort_order") or 0),
    }


def list_devices(*, conn: Conn | None = None) -> list[dict]:
    """按展示顺序读取监控设备。"""
    def _query(active: Conn) -> list[dict]:
        rows = active.execute(
            select(eg.dashboard_devices)
            .order_by(eg.dashboard_devices.c.sort_order, eg.dashboard_devices.c.id)
        ).fetchall()
        return [_public(row) for row in rows_to_dicts(rows)]
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def replace_devices(rows: list[dict], *, conn: Conn | None = None) -> list[dict]:
    """整表替换看板监控设备配置。"""
    def _replace(active: Conn) -> list[dict]:
        now = db.utc_now_iso()
        keep: set[str] = set()
        for order, row in enumerate(rows):
            device_id = str(row.get("device_id") or "").strip()
            if not device_id:
                continue
            keep.add(device_id)
            values = dict(
                name=str(row.get("name") or row.get("device_id") or "").strip(),
                step_no=str(row.get("step_no") or ""),
                step_name=str(row.get("step_name") or ""),
                enable=1 if row.get("enable", True) else 0,
                sort_order=int(row.get("sort_order") or order),
                created_at=now,
                updated_at=now,
            )
            existing = active.execute(
                select(eg.dashboard_devices.c.id).where(eg.dashboard_devices.c.device_id == device_id)
            ).fetchone()
            if existing is None:
                active.execute(eg.dashboard_devices.insert().values(device_id=device_id, **values))
            else:
                active.execute(eg.dashboard_devices.update().where(eg.dashboard_devices.c.id == existing["id"]).values(**values))
        active.execute(
            eg.dashboard_devices.delete()
            .where(eg.dashboard_devices.c.device_id.notin_(keep))
        )
        return list_devices(conn=active)
    if conn is not None:
        return _replace(conn)
    with with_conn() as own:
        return _replace(own)


def set_enabled(device_id: str, enabled: bool, *, conn: Conn | None = None) -> bool:
    """设置单个监控设备的开启状态。"""
    def _update(active: Conn) -> bool:
        result = active.execute(
            eg.dashboard_devices.update()
            .where(eg.dashboard_devices.c.device_id == device_id)
            .values(enable=1 if enabled else 0, updated_at=db.utc_now_iso())
        )
        return bool(result.rowcount)
    if conn is not None:
        return _update(conn)
    with with_conn() as own:
        return _update(own)


def is_enabled(device_id: str, *, conn: Conn | None = None) -> bool | None:
    """返回配置中的设备开启状态；设备不在配置中返回 None。"""
    def _read(active: Conn) -> bool | None:
        row = active.execute(
            select(eg.dashboard_devices.c.enable).where(
                eg.dashboard_devices.c.device_id == device_id,
            )
        ).fetchone()
        if row is None:
            return None
        return bool(row[0])
    if conn is not None:
        return _read(conn)
    with with_read_conn() as own:
        return _read(own)


def migrate_from_json(path: Path, *, conn: Conn | None = None) -> int:
    """从旧 device_config.json 迁移配置；仅在目标表为空时写入。"""
    if not path.exists():
        return 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    rows = list(data.get("devices") or [])
    if not rows:
        return 0

    def _run(active: Conn) -> int:
        if active.execute(select(eg.dashboard_devices.c.id).limit(1)).fetchone() is not None:
            return 0
        replace_devices(rows, conn=active)
        return len(rows)

    if conn is not None:
        return _run(conn)
    with with_conn() as own:
        return _run(own)
