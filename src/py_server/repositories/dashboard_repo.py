"""看板统计：从 TestRecord/TestRecordDetail 聚合。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select

from .. import engine
from ..constants import RESULT_FAIL, RESULT_PASS
from .base import Conn, rows_to_dicts, with_read_conn, with_report_read_conn


def _as_dict(row: Any) -> dict[str, Any]:
    mapping = getattr(row, "_mapping", None)
    return dict(mapping) if mapping is not None else dict(row)


def _records(start: str, end: str, device: str | None, conn: Conn) -> list[dict]:
    stmt = engine.test_records.select().where(
        engine.test_records.c.TestExecuteTime >= start,
        engine.test_records.c.TestExecuteTime < end,
    )
    if device:
        stmt = stmt.where(engine.test_records.c.Station == device)
    return rows_to_dicts(conn.execute(stmt).fetchall())


def _details(record_id: int, conn: Conn) -> list[dict]:
    stmt = engine.test_record_details.select().where(
        engine.test_record_details.c.RecordId == record_id
    )
    return rows_to_dicts(conn.execute(stmt).fetchall())


def _device_trust(conn: Conn) -> dict[str, bool]:
    """从主库最新程序状态推导设备测试结果是否可信。"""
    from sqlalchemy import select
    from .. import engine
    from .base import with_read_conn

    def _query(active_conn: Conn) -> dict[str, bool]:
        rows = active_conn.execute(
            select(
                engine.program_status_logs.c.device_id,
                engine.program_status_logs.c.trusted,
                engine.program_status_logs.c.reported_at,
            ).order_by(engine.program_status_logs.c.reported_at.asc())
        ).fetchall()
        result: dict[str, bool] = {}
        for row in rows:
            data = _as_dict(row)
            device = str(data.get("device_id") or "")
            if device:
                result[device] = bool(data.get("trusted"))
        return result

    try:
        return _query(conn)
    except Exception:
        with with_read_conn() as own:
            return _query(own)


def snapshot(conn: Conn | None, *, start: str, end: str, device: str | None) -> dict:
    """聚合测试记录；可信性由设备最新程序状态决定。"""
    if conn is None:
        with with_report_read_conn() as own:
            return snapshot(own, start=start, end=end, device=device)
    records = _records(start, end, device, conn)
    trust_by_device = _device_trust(conn)
    trusted_flags = {
        int(r["Id"]): trust_by_device.get(str(r.get("Station") or ""), True)
        for r in records
    }
    trusted_records = [r for r in records if trusted_flags[int(r["Id"])]]
    untrusted_records = [r for r in records if not trusted_flags[int(r["Id"])]]

    totals = {
        "total": len(records),
        "pass_count": sum(1 for r in records if str(r.get("Result")) == RESULT_PASS),
        "fail_count": sum(1 for r in records if str(r.get("Result")) == RESULT_FAIL),
    }
    seen_test_no: set[str] = set()
    unique_records: list[dict] = []
    for record in records:
        test_no = str(record.get("TestNo") or "")
        if test_no and test_no in seen_test_no:
            continue
        if test_no:
            seen_test_no.add(test_no)
        unique_records.append(record)
    records = unique_records
    trusted = {
        "total": len(trusted_records),
        "pass_count": sum(1 for r in trusted_records if str(r.get("Result")) == RESULT_PASS),
        "fail_count": sum(1 for r in trusted_records if str(r.get("Result")) == RESULT_FAIL),
    }
    by_device: dict[str, dict] = {}
    fail_by_item: dict[str, int] = {}
    fail_by_device: dict[str, int] = {}
    for record in trusted_records:
        station = str(record.get("Station") or "")
        result = str(record.get("Result") or "")
        bucket = by_device.setdefault(station, {
            "device_id": station, "total": 0, "pass_count": 0, "fail_count": 0
        })
        bucket["total"] += 1
        if result == RESULT_PASS:
            bucket["pass_count"] += 1
        elif result == RESULT_FAIL:
            bucket["fail_count"] += 1
    for record in records:
        if str(record.get("Result") or "") == RESULT_FAIL:
            station = str(record.get("Station") or "")
            fail_by_device[station] = fail_by_device.get(station, 0) + 1
    for record in records:
        result = str(record.get("Result") or "")
        if result != RESULT_FAIL:
            continue
        for detail in _details(int(record["Id"]), conn):
            if str(detail.get("TestResult") or "").lower() == "false":
                label = str(detail.get("TestItem") or "")
                fail_by_item[label] = fail_by_item.get(label, 0) + 1

    return {
        "window": (start, end),
        "totals": totals,
        "trusted": trusted,
        "untrusted": len(untrusted_records),
        "by_device": [by_device[key] for key in sorted(by_device)],
        "fail_by_item": [{"label": key, "count": value} for key, value in sorted(fail_by_item.items())],
        "fail_by_device": [{"label": key, "count": value} for key, value in sorted(fail_by_device.items())],
        "latest": [
            {
                "workpiece": r.get("Barcode") or "",
                "device_id": r.get("Station") or "",
                "result": r.get("Result") or "",
                "tested_at": r.get("TestExecuteTime") or "",
            }
            for r in records[:20]
        ],
    }


def business_data_count(conn: Conn | None = None) -> int:
    """统计主库业务数据量，供 seed 判断是否需要重建。"""
    if conn is None:
        with with_read_conn() as own:
            return business_data_count(own)
    b = engine.program_bindings
    v = engine.variables
    w = engine.workpieces
    count = int(conn.execute(select(func.count()).select_from(b)).fetchone()[0])
    count += int(conn.execute(select(func.count()).select_from(v)).fetchone()[0])
    from .base import with_product_flow_read_conn
    with with_product_flow_read_conn() as flow_conn:
        count += int(flow_conn.execute(select(func.count()).select_from(w)).fetchone()[0])
    return count
