"""测试记录主表与明细表的读写；SQL 只出现在本模块。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select

from .. import engine as eg
from .base import Conn, rows_to_dicts


DETAIL_RESULT_FAIL = "false"


def _row_dict(row: Any) -> dict[str, Any]:
    """把 SQLAlchemy Row 转成 dict。"""
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    if mapping is not None:
        return dict(mapping)
    if isinstance(row, dict):
        return dict(row)
    return dict(row)


def insert_record(
    conn: Conn,
    *,
    test_no: str,
    barcode: str,
    componentcode: str,
    station: str,
    fixturecode: str,
    traycode: str,
    programname: str,
    programversion: str,
    testexecutetime: str,
    testlongtime: str,
    result: str,
    isfinalreport: str,
    create_time: str,
    details: list[dict[str, Any]],
) -> int:
    """写入一条测试记录及其全部明细，返回主表 Id。"""
    failed_steps = [
        str(detail.get("TestStep") or "")
        for detail in details
        if str(detail.get("TestResult") or "") == DETAIL_RESULT_FAIL
    ]
    failed_steps = [step for step in failed_steps if step]
    conn.execute(
        eg.test_records.insert().values(
            TestNo=test_no,
            Barcode=barcode,
            ComponentCode=componentcode,
            Station=station,
            FixtureCode=fixturecode or "/",
            TrayCode=traycode or "/",
            ProgramName=programname,
            ProgramVersion=programversion,
            TestExecuteTime=testexecutetime,
            TestLongTime=testlongtime,
            Result=result,
            IsFinalReport=isfinalreport,
            FailCount=len(failed_steps),
            FailTestSteps=json.dumps(failed_steps, ensure_ascii=False),
            CreateTime=create_time,
        )
    )
    record_id = conn.lastrowid
    if record_id is None:
        pk = conn.inserted_primary_key
        record_id = int(pk[0]) if pk and pk[0] is not None else None
    if record_id is None:
        row = conn.execute(
            select(eg.test_records.c.Id).where(eg.test_records.c.TestNo == test_no)
        ).fetchone()
        record_id = int(row[0]) if row is not None else None
    if record_id is None:
        raise RuntimeError("failed to get inserted test record id")
    for detail in details:
        conn.execute(
            eg.test_record_details.insert().values(
                RecordId=record_id,
                TestItem=detail.get("TestItem") or "",
                TestStep=detail.get("TestStep") or "",
                StandardValue=detail.get("StandardValue") or "",
                UpperValue=detail.get("UpperValue") or "",
                LowerValue=detail.get("LowerValue") or "",
                MeasureValue=detail.get("MeasureValue") or "",
                TestResult=detail.get("TestResult") or "",
                TestBeginTime=detail.get("TestBeginTime") or "",
                TestEndTime=detail.get("TestEndTime") or "",
            )
        )
    return int(record_id)


def get_by_test_no(conn: Conn, test_no: str) -> dict | None:
    """按业务测试编号查询测试记录。"""
    row = conn.execute(
        select(eg.test_records).where(eg.test_records.c.TestNo == test_no)
    ).fetchone()
    return _row_dict(row) if row is not None else None


def has_barcode(conn: Conn, barcode: str) -> bool:
    """判断条码是否已有测试记录，用于复测判定。"""
    row = conn.execute(
        select(func.count())
        .select_from(eg.test_records)
        .where(eg.test_records.c.Barcode == barcode)
    ).fetchone()
    return int(row[0] or 0) > 0


def list_records(
    *,
    barcode: str | None = None,
    station: str | None = None,
    result: str | None = None,
    testexecutetime_from: str | None = None,
    testexecutetime_to: str | None = None,
    limit: int = 200,
    conn: Conn | None = None,
) -> list[dict]:
    """按条码、工位、结果和测试时间查询测试记录。"""
    from .base import with_report_read_conn

    def _query(active_conn: Conn) -> list[dict]:
        stmt = select(eg.test_records)
        if barcode:
            stmt = stmt.where(eg.test_records.c.Barcode.contains(barcode))
        if station:
            stmt = stmt.where(eg.test_records.c.Station == station)
        if result:
            stmt = stmt.where(eg.test_records.c.Result == result)
        if testexecutetime_from:
            stmt = stmt.where(eg.test_records.c.TestExecuteTime >= testexecutetime_from)
        if testexecutetime_to:
            stmt = stmt.where(eg.test_records.c.TestExecuteTime <= testexecutetime_to)
        stmt = stmt.order_by(eg.test_records.c.Id.desc()).limit(limit)
        return rows_to_dicts(active_conn.execute(stmt).fetchall())

    if conn is not None:
        return _query(conn)
    with with_report_read_conn() as own_conn:
        return _query(own_conn)


def list_details(record_id: int, *, conn: Conn | None = None) -> list[dict]:
    """按主表 Id 读取测试记录明细。"""
    from .base import with_report_read_conn

    stmt = (
        select(eg.test_record_details)
        .where(eg.test_record_details.c.RecordId == record_id)
        .order_by(eg.test_record_details.c.Id.asc())
    )
    if conn is not None:
        return rows_to_dicts(conn.execute(stmt).fetchall())
    with with_report_read_conn() as own_conn:
        return rows_to_dicts(own_conn.execute(stmt).fetchall())


def list_reports(barcode: str, *, conn: Conn | None = None, limit: int = 50) -> list[dict]:
    """按条码返回测试记录及明细，兼容产品查询历史结构。"""
    from .base import with_report_read_conn

    def _query(active_conn: Conn) -> list[dict]:
        stmt = (
            select(eg.test_records)
            .where(eg.test_records.c.Barcode == barcode)
            .order_by(eg.test_records.c.Id.desc())
            .limit(limit)
        )
        reports = rows_to_dicts(active_conn.execute(stmt).fetchall())
        for report in reports:
            report["details"] = list_details(int(report["Id"]), conn=active_conn)
        return reports

    if conn is not None:
        return _query(conn)
    with with_report_read_conn() as own_conn:
        return _query(own_conn)
