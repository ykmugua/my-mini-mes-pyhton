"""设备卡片状态：由 TestRecord/TestRecordDetail 实时聚合。"""

from __future__ import annotations

from typing import Any

from .. import config, db
from ..constants import DEVICE_STATUS_TESTING, STATUS_FAIL_TEXT, STATUS_PASS_TEXT
from .base import Conn, with_report_read_conn


def _as_dict(row: Any) -> dict[str, Any]:
    """兼容 SQLAlchemy Row 与 Conn 包装 Row。"""
    mapping = getattr(row, "_mapping", None)
    if mapping is not None:
        return dict(mapping)
    return dict(row)


def get_by_device(device_id: str, conn: Conn | None = None) -> dict | None:
    """读取设备最新测试记录并转换为卡片汇总结构。"""
    from sqlalchemy import select
    from .. import engine

    def _query(active_conn: Conn) -> dict | None:
        row = active_conn.execute(
            select(engine.test_records)
            .where(engine.test_records.c.Station == device_id)
            .order_by(engine.test_records.c.Id.desc())
            .limit(1)
        ).fetchone()
        if row is None:
            return None
        data = _as_dict(row)
        records = active_conn.execute(
            select(engine.test_records).where(engine.test_records.c.Station == device_id)
        ).fetchall()
        total = len(records)
        fail_count = sum(1 for r in records if str(_as_dict(r).get("Result")) == "FAIL")
        passed = sum(1 for r in records if str(_as_dict(r).get("Result")) == "PASS")
        first_seen: dict[str, int] = {}
        for r in records:
            item = _as_dict(r)
            code = str(item.get("Barcode") or "")
            rid = int(item.get("Id") or 0)
            if code:
                first_seen[code] = min(first_seen.get(code, rid), rid)
        retest_pass = sum(
            1 for r in records
            if str(_as_dict(r).get("Result")) == "PASS"
            and first_seen.get(str(_as_dict(r).get("Barcode") or ""), 0) != int(_as_dict(r).get("Id") or 0)
        )
        result = str(data.get("Result") or "")
        status = STATUS_FAIL_TEXT if result == "FAIL" else STATUS_PASS_TEXT
        duration = db.parse_ts(data.get("TestLongTime"))
        duration_seconds = int((duration - db.parse_ts("1970/1/1 00:00:00.000")).total_seconds()) if duration else 0
        since = db.parse_ts(data.get("TestExecuteTime"))
        return {
            "device_id": device_id,
            "name": device_id,
            "status": status,
            "barcode": data.get("Barcode") or "无条码",
            "total": total,
            "first_pass": max(0, passed - retest_pass),
            "retest_pass": retest_pass,
            "fail": fail_count,
            "status_since": int(since.timestamp()) if since else 0,
            "test_duration": max(0, duration_seconds),
        }

    if conn is not None:
        return _query(conn)
    with with_report_read_conn() as own:
        return _query(own)


def get_all(conn: Conn | None = None) -> list[dict]:
    """读取所有有测试记录的设备卡片。"""
    from sqlalchemy import select
    from .. import engine

    with with_report_read_conn() as own:
        rows = own.execute(select(engine.test_records.c.Station).distinct()).fetchall()
    return [item for device in (str(row[0]) for row in rows) if (item := get_by_device(device, conn))]


def list_fail_details(device_id: str, conn: Conn | None = None, limit: int = 50) -> list[dict]:
    """由测试记录明细生成失败项列表。"""
    from sqlalchemy import select
    from .. import engine

    with with_report_read_conn() as own:
        rows = own.execute(
            select(engine.test_records, engine.test_record_details)
            .join(engine.test_record_details, engine.test_records.c.Id == engine.test_record_details.c.RecordId)
            .where(
                engine.test_records.c.Station == device_id,
                engine.test_record_details.c.TestResult == "false",
            )
            .order_by(engine.test_records.c.Id.desc())
            .limit(limit)
        ).fetchall()
    return [
        {
            "test_item": _as_dict(row).get("TestItem"),
            "barcode": _as_dict(row).get("Barcode"),
            "failed_at": _as_dict(row).get("TestExecuteTime"),
        }
        for row in rows
    ]


def ensure_device(conn: Conn, device_id: str, name: str) -> None:
    """兼容旧调用：卡片状态改为实时聚合，不再单独建汇总行。"""


def apply_result(conn: Conn, **kwargs: Any) -> None:
    """兼容旧调用：结果已由 TestRecord/TestRecordDetail 写入。"""


def apply_test_start(conn: Conn, **kwargs: Any) -> None:
    """兼容旧调用：测试中状态由设备状态和心跳维护，不再写汇总表。"""
