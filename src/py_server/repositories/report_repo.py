"""测试记录仓储入口。"""

from __future__ import annotations

from . import report_details_store
from .base import Conn


def get_by_request_id(conn: Conn, request_id: str) -> dict | None:
    record = report_details_store.get_by_test_no(conn, request_id)
    if record is None:
        return None
    return {
        "request_id": record.get("test_no") or "",
        "barcode": record.get("barcode") or "",
        "devicecode": record.get("device_code") or "",
        "result": record.get("result") or "",
    }


def insert_report(conn: Conn, *, report: dict, details: list[dict], report_engine=None) -> int:
    return report_details_store.insert_record(
        conn,
        test_no=report["request_id"],
        barcode=report["barcode"],
        componentcode=report["componentcode"],
        component_id=report.get("component_id"),
        devicecode=report.get("devicecode") or report.get("station") or "",
        device_id=report.get("device_id"),
        fixturecode=report.get("fixturecode") or "/",
        needle_bed_id=report.get("needle_bed_id"),
        program_version_id=report.get("program_version_id"),
        testunit=report.get("testunit"),
        traycode=report.get("traycode") or "/",
        programname=report["programname"],
        programversion=report["programversion"],
        step_no=report.get("step_no"),
        process_code=report.get("process_code"),
        process_id=report.get("process_id"),
        step_id=report.get("step_id"),
        testexecutetime=report["testexecutetime"],
        testlongtime=report["testlongtime"],
        result=report["result"],
        isfinalreport=report["isfinalreport"],
        create_time=report["created_at"],
        details=details,
    )


def list_reports(barcode: str, conn: Conn, limit: int = 50, report_engine=None) -> list[dict]:
    records = report_details_store.list_reports(barcode, conn=conn, limit=limit)
    for record in records:
        record["request_id"] = record.get("test_no") or ""
        record["componentcode"] = record.get("component_code") or ""
        record["devicecode"] = record.get("device_code") or ""
        record["fixturecode"] = record.get("fixture_code") or "/"
        record["programname"] = record.get("program_name") or ""
        record["programversion"] = record.get("program_version") or ""
        record["testexecutetime"] = record.get("test_execute_time") or ""
        record["testlongtime"] = record.get("test_long_time") or ""
        record["result"] = record.get("result") or ""
        record["isfinalreport"] = "true" if record.get("is_final_report") else "false"
    return records


def has_barcode(conn: Conn, barcode: str) -> bool:
    return report_details_store.has_barcode(conn, barcode)
