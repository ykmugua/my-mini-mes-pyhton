"""设备心跳仓储：新版 last_seen_at 为时间字符串。"""

from __future__ import annotations

import time

from sqlalchemy import select

from .. import db, engine
from .base import Conn, with_conn, with_read_conn

table = engine.device_heartbeats


def _now_text(now_ts: int | None = None) -> tuple[int, str]:
    ts = int(now_ts if now_ts is not None else time.time())
    return ts, db.format_time(db.parse_ts(ts))


def touch(device_id: str, *, conn: Conn | None = None, now_ts: int | None = None) -> int:
    ts, text = _now_text(now_ts)
    def _ensure_device(active: Conn) -> None:
        exists = active.execute(select(engine.devices.c.id).where(engine.devices.c.device_id == device_id)).fetchone()
        if exists is None:
            active.execute(engine.devices.insert().values(
                device_id=device_id, device_name=device_id, device_model="",
                station_id=None, enabled=1, remark="",
            ))
    if conn is not None:
        _ensure_device(conn)
        row = conn.execute(select(table).where(table.c.device_id == device_id)).fetchone()
        if row is None:
            conn.execute(table.insert().values(device_id=device_id, last_seen_at=text, created_at=text, updated_at=text))
        else:
            conn.execute(table.update().where(table.c.device_id == device_id).values(last_seen_at=text, updated_at=text))
        return ts
    with with_conn() as own:
        _ensure_device(own)
        return touch(device_id, conn=own, now_ts=ts)


def last_seen_at(device_id: str, *, conn: Conn | None = None) -> int | None:
    def _read(active: Conn) -> int | None:
        row = active.execute(select(table.c.last_seen_at).where(table.c.device_id == device_id)).fetchone()
        parsed = db.parse_ts(row[0]) if row is not None else None
        return int(parsed.timestamp()) if parsed is not None else None
    if conn is not None:
        return _read(conn)
    with with_read_conn() as own:
        return _read(own)
