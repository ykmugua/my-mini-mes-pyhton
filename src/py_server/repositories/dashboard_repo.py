"""看板统计：从新版 test_records / test_record_details 聚合。"""

from __future__ import annotations

from sqlalchemy import select

from .. import engine
from ..constants import RESULT_FAIL, RESULT_PASS
from .base import Conn, rows_to_dicts, with_read_conn


def _as_dict(row) -> dict:
    mapping = getattr(row, "_mapping", None)
    return dict(mapping) if mapping is not None else dict(row)


def _records(start: str, end: str, device: str | None, conn: Conn) -> list[dict]:
    stmt = select(engine.test_records).where(
        engine.test_records.c.test_execute_time >= start,
        engine.test_records.c.test_execute_time < end,
    )
    if device:
        stmt = stmt.where(engine.test_records.c.station_code == device)
    return rows_to_dicts(conn.execute(stmt).fetchall())


def _details(record_id: int, conn: Conn) -> list[dict]:
    return rows_to_dicts(conn.execute(
        select(engine.test_record_details).where(engine.test_record_details.c.record_id == record_id)
    ).fetchall())


def _device_trust(conn: Conn) -> dict[str, bool]:
    """按设备汇总最近一次程序状态；这是看板可信性过滤的唯一事实来源。"""
    rows = conn.execute(select(engine.program_status_logs)).fetchall()
    result: dict[str, bool] = {}
    for row in rows:
        data = _as_dict(row)
        if data.get("device_id"):
            result[str(data["device_id"])] = bool(data.get("trusted"))
    return result


def snapshot(conn: Conn | None = None, *, start: str, end: str, device: str | None = None) -> dict:
    """返回看板统计快照；trusted_records 是可信报告集合。"""
    if conn is None:
        with with_read_conn() as own:
            return snapshot(own, start=start, end=end, device=device)
    records = _records(start, end, device, conn)
    trust_by_device = _device_trust(conn)
    flags = {
        int(r["id"]): trust_by_device.get(str(r.get("device_id") or ""), True)
        for r in records
    }
    trusted_records = [r for r in records if flags[int(r["id"])]]
    untrusted = [r for r in records if not flags[int(r["id"])]]
    totals = {
        "total": len(records),
        "pass_count": sum(1 for r in records if r.get("result") == RESULT_PASS),
        "fail_count": sum(1 for r in records if r.get("result") == RESULT_FAIL),
    }
    trusted_summary = {
        "total": len(trusted_records),
        "pass_count": sum(1 for r in trusted_records if r.get("result") == RESULT_PASS),
        "fail_count": sum(1 for r in trusted_records if r.get("result") == RESULT_FAIL),
    }
    by_device: dict[str, dict] = {}
    fail_by_item: dict[str, int] = {}
    fail_by_device: dict[str, int] = {}
    for record in trusted_records:
        station = str(record.get("station_code") or "")
        bucket = by_device.setdefault(station, {"device_id": station, "total": 0, "pass_count": 0, "fail_count": 0})
        bucket["total"] += 1
        if record.get("result") == RESULT_PASS:
            bucket["pass_count"] += 1
        elif record.get("result") == RESULT_FAIL:
            bucket["fail_count"] += 1
    for record in records:
        if record.get("result") == RESULT_FAIL:
            station = str(record.get("station_code") or "")
            fail_by_device[station] = fail_by_device.get(station, 0) + 1
            for detail in _details(int(record["id"]), conn):
                if str(detail.get("test_result") or "").lower() in {"false", "0"}:
                    label = str(detail.get("test_item") or "")
                    fail_by_item[label] = fail_by_item.get(label, 0) + 1
    return {
        "window": (start, end),
        "totals": totals,
        "trusted": trusted_summary,
        "untrusted": len(untrusted),
        "by_device": [by_device[key] for key in sorted(by_device)],
        "fail_by_item": [{"label": key, "count": value} for key, value in sorted(fail_by_item.items())],
        "fail_by_device": [{"label": key, "count": value} for key, value in sorted(fail_by_device.items())],
        "latest": [
            {
                "workpiece": r.get("barcode") or "",
                "device_id": r.get("device_id") or "",
                "result": r.get("result") or "",
                "tested_at": r.get("test_execute_time") or "",
            }
            for r in records[:20]
        ],
    }


def business_data_count(conn: Conn | None = None) -> int:
    if conn is None:
        with with_read_conn() as own:
            return business_data_count(own)
    count = 0
    for table in (engine.program_bindings, engine.variables, engine.flow_workpieces):
        count += int(conn.execute(select(__import__("sqlalchemy").func.count()).select_from(table)).fetchone()[0])
    return count
