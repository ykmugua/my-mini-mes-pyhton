"""测试记录仓储入口：统一写入 TestRecord/TestRecordDetail。"""

from __future__ import annotations

from . import report_details_store
from .base import Conn


def get_by_request_id(conn: Conn, request_id: str) -> dict | None:
    """按 V1.3 业务幂等键查询测试记录。"""
    record = report_details_store.get_by_test_no(conn, request_id)
    if record is None:
        return None
    return {
        "request_id": record.get("TestNo") or "",
        "barcode": record.get("Barcode") or "",
        "station": record.get("Station") or "",
        "result": record.get("Result") or "",
    }


def insert_report(
    conn: Conn,
    *,
    report: dict,
    details: list[dict],
    report_engine=None,
) -> int:
    """写入统一测试记录主子表，返回主表 Id。"""
    return report_details_store.insert_record(
        conn,
        test_no=report["request_id"],
        barcode=report["barcode"],
        componentcode=report["componentcode"],
        station=report["station"],
        fixturecode=report.get("fixturecode") or "/",
        traycode=report.get("traycode") or "/",
        programname=report["programname"],
        programversion=report["programversion"],
        testexecutetime=report["testexecutetime"],
        testlongtime=report["testlongtime"],
        result=report["result"],
        isfinalreport=report["isfinalreport"],
        create_time=report["created_at"],
        details=details,
    )


def list_reports(barcode: str, conn: Conn, limit: int = 50, report_engine=None) -> list[dict]:
    """按条码查询测试记录及明细。"""
    records = report_details_store.list_reports(barcode, conn=conn, limit=limit)
    for record in records:
        record["request_id"] = record.get("TestNo") or ""
        record["barcode"] = record.get("Barcode") or ""
        record["componentcode"] = record.get("ComponentCode") or ""
        record["station"] = record.get("Station") or ""
        record["fixturecode"] = record.get("FixtureCode") or "/"
        record["programname"] = record.get("ProgramName") or ""
        record["programversion"] = record.get("ProgramVersion") or ""
        record["testexecutetime"] = record.get("TestExecuteTime") or ""
        record["testlongtime"] = record.get("TestLongTime") or ""
        record["result"] = record.get("Result") or ""
        record["isfinalreport"] = record.get("IsFinalReport") or "false"
    return records


def has_barcode(conn: Conn, barcode: str) -> bool:
    """判断条码是否已有测试记录。"""
    return report_details_store.has_barcode(conn, barcode)
