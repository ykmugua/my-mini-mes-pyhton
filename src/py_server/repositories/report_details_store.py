"""测试记录主子表仓储：新版 test_records / test_record_details。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select

from .. import db, engine as eg
from .base import Conn, rows_to_dicts, with_conn, with_read_conn


DETAIL_RESULT_FAIL = 0


def _row_dict(row: Any) -> dict[str, Any]:
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    return dict(mapping) if mapping is not None else dict(row)


def _workpiece_id(conn: Conn, barcode: str) -> int | None:
    row = conn.execute(select(eg.flow_workpieces.c.id).where(eg.flow_workpieces.c.barcode == barcode)).fetchone()
    return int(row[0]) if row is not None else None


def _lookup(conn: Conn, table, value: str, field: str) -> int | None:
    if not value:
        return None
    row = conn.execute(select(table.c.id).where(table.c[field] == value)).fetchone()
    return int(row[0]) if row is not None else None


def _ensure_lookup(conn: Conn, table, value: str, field: str, payload: dict) -> int | None:
    if not value:
        return None
    row = conn.execute(select(table.c.id).where(table.c[field] == value)).fetchone()
    if row is not None:
        return int(row[0])
    conn.execute(table.insert().values(**payload))
    row = conn.execute(select(table.c.id).where(table.c[field] == value)).fetchone()
    return int(row[0]) if row is not None else None


def insert_record(conn: Conn, *, test_no: str, barcode: str, componentcode: str, station: str,
                  fixturecode: str, traycode: str, programname: str, programversion: str,
                  step_no: str | None = None, process_code: str | None = None,
                  testexecutetime: str, testlongtime: str, result: str, isfinalreport: str,
                  create_time: str, details: list[dict[str, Any]]) -> int:
    failed_steps = [
        str(detail.get("TestStep") or "") for detail in details
        if str(detail.get("TestResult") or "").lower() in {"false", "0"}
    ]
    failed_steps = [step for step in failed_steps if step]
    # 先确保产品主数据存在，再创建工件档案（flow_workpieces 外键指向 products）。
    if componentcode:
        _ensure_lookup(conn, eg.products, componentcode, "product_model", {
            "product_model": componentcode,
            "product_name": componentcode,
            "default_process_code": "PROC-001",
            "remark": "",
            "enabled": 1,
            "created_at": "",
            "updated_at": "",
        })
    from . import flow_store
    workpiece_id = _workpiece_id(conn, barcode)
    if workpiece_id is None:
        workpiece_id = flow_store.get_or_create_workpiece(conn, barcode, componentcode, "")["id"]
    station_code = station or ""
    device_id = station or None
    if device_id and _lookup(conn, eg.devices, device_id, "device_id") is None:
        conn.execute(eg.devices.insert().values(
            device_id=device_id, device_name=device_id, device_model="",
            station_id=None, enabled=1, remark="",
        ))
    tray_code = traycode or None
    if tray_code and _lookup(conn, eg.trays, tray_code, "traycode") is None:
        conn.execute(eg.trays.insert().values(
            traycode=tray_code, tray_name=tray_code, tray_model="",
            capacity=None, enabled=1, remark="",
        ))
    fixture_code = fixturecode or "/"
    if fixture_code and fixture_code != "/" and _lookup(conn, eg.needle_beds, fixture_code, "needle_bed_code") is None:
        conn.execute(eg.needle_beds.insert().values(
            needle_bed_code=fixture_code, needle_bed_name=fixture_code,
            needle_bed_number="", needle_bed_model="", unit_count=1,
            enabled=1, remark="",
        ))
    payload = {
        "test_no": test_no,
        "workpiece_id": int(workpiece_id),
        "barcode": barcode,
        "product_model": componentcode,
        "component_code": componentcode,
        "station_code": station_code,
        "fixture_code": None if fixture_code == "/" else fixture_code,
        "tray_code": None if tray_code == "/" else tray_code,
        "process_code": (
            process_code
            if process_code and _lookup(conn, eg.processes, process_code, "process_code")
            else None
        ),
        "step_no": None,
        "station_id": None,
        "device_id": device_id,
        "needle_bed_id": _lookup(conn, eg.needle_beds, fixture_code, "needle_bed_code") if fixture_code != "/" else None,
        "program_name": programname,
        "program_version": programversion,
        "test_execute_time": testexecutetime,
        "test_long_time": str(testlongtime or ""),
        "result": result,
        "is_final_report": str(isfinalreport or "false").lower(),
        "fail_count": len(failed_steps),
        "fail_test_steps": json.dumps(failed_steps, ensure_ascii=False),
        "create_time": create_time or "",
    }
    conn.execute(eg.test_records.insert().values(**payload))
    record_id = conn.lastrowid
    if record_id is None:
        pk = conn.inserted_primary_key
        record_id = int(pk[0]) if pk and pk[0] is not None else None
    if record_id is None:
        row = conn.execute(select(eg.test_records.c.id).where(eg.test_records.c.test_no == test_no)).fetchone()
        record_id = int(row[0]) if row is not None else None
    if record_id is None:
        raise RuntimeError("failed to get inserted test record id")
    for detail in details:
        conn.execute(eg.test_record_details.insert().values(
            record_id=record_id,
            test_item=detail.get("TestItem") or "",
            test_step=detail.get("TestStep") or "",
            standard_value=detail.get("StandardValue") or "",
            upper_value=detail.get("UpperValue") or "",
            lower_value=detail.get("LowerValue") or "",
            measure_value=detail.get("MeasureValue") or "",
            test_result=(
                "false"
                if str(detail.get("TestResult") or "").lower() in {"false", "0"}
                else "true"
            ),
            test_begin_time=detail.get("TestBeginTime") or "",
            test_end_time=detail.get("TestEndTime") or "",
        ))
    return int(record_id)


def _duration_seconds(text: str) -> int:
    try:
        parts = str(text).split(":")
        return max(0, int(int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])))
    except Exception:
        return 0


def get_by_test_no(conn: Conn, test_no: str) -> dict | None:
    row = conn.execute(select(eg.test_records).where(eg.test_records.c.test_no == test_no)).fetchone()
    return _row_dict(row) if row is not None else None


def has_barcode(conn: Conn, barcode: str) -> bool:
    row = conn.execute(select(func.count()).select_from(eg.test_records).where(eg.test_records.c.barcode == barcode)).fetchone()
    return int(row[0] or 0) > 0


def list_records(*, barcode: str | None = None, station: str | None = None,
                 result: str | None = None, testexecutetime_from: str | None = None,
                 testexecutetime_to: str | None = None, limit: int = 200,
                 conn: Conn | None = None) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        stmt = select(eg.test_records)
        if barcode:
            stmt = stmt.where(eg.test_records.c.barcode.contains(barcode))
        if station:
            stmt = stmt.where(eg.test_records.c.station_code == station)
        if result:
            stmt = stmt.where(eg.test_records.c.result == result)
        if testexecutetime_from:
            stmt = stmt.where(eg.test_records.c.test_execute_time >= testexecutetime_from)
        if testexecutetime_to:
            stmt = stmt.where(eg.test_records.c.test_execute_time <= testexecutetime_to)
        stmt = stmt.order_by(eg.test_records.c.id.desc()).limit(limit)
        return rows_to_dicts(active.execute(stmt).fetchall())
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def list_details(record_id: int, *, conn: Conn | None = None) -> list[dict]:
    stmt = select(eg.test_record_details).where(eg.test_record_details.c.record_id == record_id).order_by(eg.test_record_details.c.id)
    if conn is not None:
        return rows_to_dicts(conn.execute(stmt).fetchall())
    with with_read_conn() as own:
        return rows_to_dicts(own.execute(stmt).fetchall())


def list_reports(barcode: str, *, conn: Conn | None = None, limit: int = 50) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        rows = list_records(barcode=barcode, limit=limit, conn=active)
        for row in rows:
            details = list_details(int(row["id"]), conn=active)
            row["details"] = [{
                **detail,
                "Id": detail.get("id"),
                "RecordId": detail.get("record_id"),
                "TestItem": detail.get("test_item") or "",
                "TestStep": detail.get("test_step") or "",
                "StandardValue": detail.get("standard_value") or "",
                "UpperValue": detail.get("upper_value") or "",
                "LowerValue": detail.get("lower_value") or "",
                "MeasureValue": detail.get("measure_value") or "",
                "TestResult": str(detail.get("test_result") or "false").lower(),
                "TestBeginTime": detail.get("test_begin_time") or "",
                "TestEndTime": detail.get("test_end_time") or "",
            } for detail in details]
            row["TestNo"] = row.get("test_no") or ""
            row["Barcode"] = row.get("barcode") or ""
            row["ComponentCode"] = row.get("component_code") or ""
            row["Station"] = row.get("station_code") or ""
            row["FixtureCode"] = row.get("fixture_code") or "/"
            row["TrayCode"] = row.get("tray_code") or "/"
            row["ProgramName"] = row.get("program_name") or ""
            row["ProgramVersion"] = row.get("program_version") or ""
            row["TestExecuteTime"] = row.get("test_execute_time") or ""
            row["TestLongTime"] = row.get("test_long_time") or ""
            row["Result"] = row.get("result") or ""
            row["IsFinalReport"] = str(row.get("is_final_report") or "false")
            row["FailCount"] = row.get("fail_count") or 0
            row["FailTestSteps"] = row.get("fail_test_steps") or "[]"
            row["CreateTime"] = row.get("create_time") or ""
        return rows
    if conn is not None:
        return _query(conn)
    with with_read_conn() as own:
        return _query(own)


def reset_all() -> None:
    with with_conn() as conn:
        conn.execute(eg.test_record_details.delete())
        conn.execute(eg.test_records.delete())
