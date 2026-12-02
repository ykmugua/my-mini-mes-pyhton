"""设备卡片聚合：新版 test_records。"""

from __future__ import annotations

from sqlalchemy import select

from .. import db, engine
from ..constants import STATUS_FAIL_TEXT, STATUS_PASS_TEXT
from .base import Conn, with_read_conn


def _as_dict(row) -> dict:
    mapping = getattr(row, "_mapping", None)
    return dict(mapping) if mapping is not None else dict(row)


def _duration_seconds(value: object) -> int:
    """把 HH:mm:ss.SSS 文本或旧整数秒统一转换为秒。"""
    if value in (None, ""):
        return 0
    if isinstance(value, (int, float)):
        return max(0, int(value))
    try:
        parts = str(value).split(":")
        if len(parts) == 3:
            return max(0, int(int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])))
        return max(0, int(float(parts[0])))
    except (TypeError, ValueError):
        return 0


def get_by_device(device_id: str, conn: Conn | None = None) -> dict | None:
    def _query(active: Conn) -> dict | None:
        rows = active.execute(
            select(engine.test_records)
            .where(engine.test_records.c.station_code == device_id)
            .order_by(engine.test_records.c.id.desc())
        ).fetchall()
        if not rows:
            return None
        records = [_as_dict(row) for row in rows]
        latest = records[0]
        first_seen: dict[str, int] = {}
        for record in records:
            barcode = str(record.get("barcode") or "")
            first_seen[barcode] = min(first_seen.get(barcode, int(record["id"])), int(record["id"]))
        retest_pass = sum(
            1 for r in records
            if r.get("result") == "PASS" and first_seen.get(str(r.get("barcode") or ""), 0) != int(r["id"])
        )
        passed = sum(1 for r in records if r.get("result") == "PASS")
        executed = db.parse_ts(latest.get("test_execute_time"))
        return {
            "device_id": device_id,
            "name": device_id,
            "status": STATUS_FAIL_TEXT if latest.get("result") == "FAIL" else STATUS_PASS_TEXT,
            "barcode": latest.get("barcode") or "无条码",
            "total": len(records),
            "first_pass": max(0, passed - retest_pass),
            "retest_pass": retest_pass,
            "fail": sum(1 for r in records if r.get("result") == "FAIL"),
            "status_since": int(executed.timestamp()) if executed else 0,
            "test_duration": _duration_seconds(latest.get("test_long_time")),
        }
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def get_all(conn: Conn | None = None) -> list[dict]:
    with with_read_conn() as own:
        rows = own.execute(select(engine.test_records.c.device_id).distinct()).fetchall()
    return [item for row in rows if row[0] and (item := get_by_device(str(row[0]), conn))]


def list_fail_details(device_id: str, conn: Conn | None = None, limit: int = 50) -> list[dict]:
    with with_read_conn() as own:
        rows = own.execute(
            select(engine.test_records, engine.test_record_details)
            .join(engine.test_record_details, engine.test_records.c.id == engine.test_record_details.c.record_id)
            .where(
                engine.test_records.c.station_code == device_id,
                engine.test_record_details.c.test_result == "false",
            )
            .order_by(engine.test_records.c.id.desc())
            .limit(limit)
        ).fetchall()
    return [
        {
            "test_item": _as_dict(row).get("test_item") or "",
            "barcode": _as_dict(row).get("barcode") or "",
            "failed_at": _as_dict(row).get("test_execute_time") or "",
        }
        for row in rows
    ]


def ensure_device(conn: Conn, device_id: str, name: str) -> None:
    return None


def apply_result(conn: Conn, **kwargs) -> None:
    return None


def apply_test_start(conn: Conn, **kwargs) -> None:
    return None
