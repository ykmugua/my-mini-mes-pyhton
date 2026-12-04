"""测试记录主子表仓储：新版 test_records / test_record_details。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select

from .. import db, engine as eg
from .base import Conn, resolve_device_id, rows_to_dicts, with_conn, with_read_conn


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


def insert_record(conn: Conn, *, test_no: str, barcode: str, componentcode: str, devicecode: str,
                  fixturecode: str, traycode: str, testunit: int | None = None,
                  programname: str = "", programversion: str = "",
                  component_id: int | None = None, device_id: int | None = None,
                  needle_bed_id: int | None = None, program_version_id: int | None = None,
                  process_id: int | None = None, step_id: int | None = None,
                  step_no: str | None = None, process_code: str | None = None,
                  testexecutetime: str, testlongtime: str, result: str, isfinalreport: str,
                  create_time: str, details: list[dict[str, Any]]) -> int:
    failed_steps = [
        str(detail.get("TestStep") or "") for detail in details
        if str(detail.get("TestResult") or "").lower() in {"false", "0"}
    ]
    failed_steps = [step for step in failed_steps if step]
    from . import flow_store
    workpiece_id = _workpiece_id(conn, barcode)
    if workpiece_id is None:
        workpiece_id = flow_store.get_or_create_workpiece(conn, barcode, componentcode, "")["id"]
    device_code = devicecode or ""
    tray_code = traycode or None
    fixture_code = fixturecode or "/"
    payload = {
        "test_no": test_no,
        "workpiece_id": int(workpiece_id),
        "barcode": barcode,
        "component_code": componentcode,
        "component_id": component_id,
        "device_code": device_code,
        "fixture_code": fixture_code or "/",
        "process_code": process_code,
        "process_id": process_id,
        "step_no": step_no,
        "step_id": step_id,
        "device_id": device_id,
        "needle_bed_id": needle_bed_id,
        "program_version_id": program_version_id,
        "unit_no": testunit,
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


def list_records(*, barcode: str | None = None, devicecode: str | None = None,
                 result: str | None = None, testexecutetime_from: str | None = None,
                 testexecutetime_to: str | None = None, limit: int = 200,
                 conn: Conn | None = None) -> list[dict]:
    def _query(active: Conn) -> list[dict]:
        stmt = select(eg.test_records)
        if barcode:
            stmt = stmt.where(eg.test_records.c.barcode.contains(barcode))
        if devicecode:
            stmt = stmt.where(eg.test_records.c.device_code == devicecode)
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


def list_records_by_ids(record_ids: list[int], *, conn: Conn | None = None) -> list[dict]:
    """按测试记录内部 ID 精确读取，保持传入顺序。"""
    if not record_ids:
        return []
    def _query(active: Conn) -> list[dict]:
        result: dict[int, dict] = {}
        for record_id in record_ids:
            row = active.execute(
                select(eg.test_records).where(eg.test_records.c.id == record_id)
            ).fetchone()
            if row is not None:
                result[int(record_id)] = rows_to_dicts([row])[0]
        return [result[record_id] for record_id in record_ids if record_id in result]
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
            row["Station"] = row.get("device_code") or ""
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
