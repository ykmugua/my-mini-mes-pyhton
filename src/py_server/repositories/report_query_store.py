"""测试记录查询的只读聚合入口。"""

from __future__ import annotations

from typing import Any, Iterator

from .. import config, engine as eg
from ..constants import ALL_OPTION, BOARD_LOCK, BOARD_NORMAL, RESULT_FAIL, RESULT_PASS, TRUE_TEXT
from . import master_data_repo, report_details_store
from .base import with_read_conn


def report_engines() -> Iterator[tuple[str, Any]]:
    """统一报告库只有一个；保留 tuple 形状以兼容现有调用。"""
    yield "", eg.get_details_engine()


def _record_to_row(record: dict[str, Any]) -> dict[str, Any]:
    """把 TestRecord 字段映射为 UI 当前使用的报告行结构。"""
    failed_steps: list[str] = []
    try:
        import json

        value = record.get("FailTestSteps") or "[]"
        parsed = json.loads(value) if isinstance(value, str) else value
        if isinstance(parsed, list):
            failed_steps = [str(item) for item in parsed]
    except (TypeError, ValueError):
        failed_steps = []
    return {
        "id": record.get("Id"),
        "Id": record.get("Id"),
        "barcode": record.get("Barcode") or "",
        "Barcode": record.get("Barcode") or "",
        "componentcode": record.get("ComponentCode") or "",
        "ComponentCode": record.get("ComponentCode") or "",
        "station": record.get("Station") or "",
        "Station": record.get("Station") or "",
        "fixturecode": record.get("FixtureCode") or "/",
        "traycode": record.get("TrayCode") or "/",
        "programname": record.get("ProgramName") or "",
        "programversion": record.get("ProgramVersion") or "",
        "testexecutetime": record.get("TestExecuteTime") or "",
        "testlongtime": record.get("TestLongTime") or "",
        "result": record.get("Result") or "",
        "Result": record.get("Result") or "",
        "isfinalreport": record.get("IsFinalReport") or "false",
        "IsFinalReport": record.get("IsFinalReport") or "false",
        "failed_step": ",".join(failed_steps),
        "FailedTestSteps": failed_steps,
        "FailCount": int(record.get("FailCount") or 0),
        "source_db": config.details_db_path().name,
    }


def list_report_index(barcode: str | None = None, step_no: str | None = None) -> list[dict]:
    """按条码和工序列出测试记录。"""
    records = report_details_store.list_records(barcode=barcode)
    rows = [_record_to_row(record) for record in records]
    return [row for row in rows if not step_no or _record_step_no(row) == step_no]


def _record_step_no(row: dict[str, Any]) -> str:
    """从测试明细推导工序号；无法推导时返回空字符串。"""
    details = report_details_store.list_details(int(row["id"]))
    for detail in details:
        step = str(detail.get("TestStep") or "")
        if step.startswith("S"):
            digits = ""
            for char in step[1:]:
                if not char.isdigit():
                    break
                digits += char
            if digits:
                return str(int(digits))
    return ""


def list_details(table: str, step_no: str | None = None) -> list[dict]:
    """兼容旧调用：table 可为数字 RecordId 或旧 SN_<...> 表名。"""
    try:
        record_id = int(table)
    except (TypeError, ValueError):
        return _list_details_by_legacy_table(table)
    return report_details_store.list_details(record_id)


def _list_details_by_legacy_table(table: str) -> list[dict]:
    """旧 SN_<step>_<barcode>_<hash> 表名映射为按条码查询最新记录明细。"""
    parts = str(table or "").split("_")
    if len(parts) < 4 or parts[0] != "SN":
        return []
    barcode = parts[2]
    records = report_details_store.list_records(barcode=barcode, limit=1)
    if not records:
        return []
    return report_details_store.list_details(int(records[0]["Id"]))


def latest_traycodes() -> list[dict]:
    """按条码返回最后一次测试上报的载具号。"""
    rows = report_details_store.list_records(limit=10000)
    latest: dict[str, tuple[str, int]] = {}
    for row in rows:
        barcode = str(row.get("Barcode") or "")
        if not barcode:
            continue
        key = (str(row.get("TrayCode") or "/"), int(row.get("Id") or 0))
        if barcode not in latest or key[1] > latest[barcode][1]:
            latest[barcode] = key
    return [
        {"barcode": barcode, "traycode": value[0]}
        for barcode, value in sorted(latest.items())
    ]


def filter_options() -> dict:
    """测试报告筛选选项。"""
    records = report_details_store.list_records(limit=10000)
    products = {str(r.get("ComponentCode") or "") for r in records}
    barcodes = {str(r.get("Barcode") or "") for r in records}
    traycodes = {str(r.get("TrayCode") or "") for r in records}
    fixturecodes = {str(r.get("FixtureCode") or "") for r in records}
    stations = {str(r.get("Station") or "") for r in records}
    step_values: set[str] = set()
    for record in records:
        row = _record_to_row(record)
        step = _record_step_no(row)
        if step:
            step_values.add(step)
    for values in (products, barcodes, traycodes, fixturecodes, stations, step_values):
        values.discard("")
    step_names = {
        str(row.get("step_no") or ""): str(row.get("step_name") or "")
        for row in master_data_repo.list_steps()
    }
    default_path = config.details_db_path()
    steps = [
        {
            "step_no": step_no,
            "step_name": step_names.get(step_no, ""),
            "db_name": default_path.name,
        }
        for step_no in sorted(set(step_names) | step_values)
        if step_no
    ]
    if default_path.exists():
        steps.insert(0, {
            "step_no": "",
            "step_name": f"默认库（{default_path.name}）",
            "db_name": default_path.name,
        })
    return {
        "products": sorted(products),
        "barcodes": sorted(barcodes),
        "traycodes": sorted(traycodes),
        "fixturecodes": sorted(fixturecodes),
        "stations": sorted(stations),
        "steps": steps,
    }


def query_reports(
    *,
    product: str | None = None,
    step_no: str | None = None,
    barcode: str | None = None,
    traycode: str | None = None,
    fixturecode: str | None = None,
    result: str | None = None,
    board_status: str | None = None,
    isfinalreport: str | None = None,
    last_report_device: str | None = None,
    limit: int = 200,
) -> list[dict]:
    """按条码、工位、结果和时间等条件查询测试记录。"""
    records = report_details_store.list_records(
        barcode=barcode,
        station=last_report_device,
        result=result,
        limit=limit,
    )
    rows = [_record_to_row(record) for record in records]
    if step_no:
        rows = [row for row in rows if _record_step_no(row) == step_no]
    filtered: list[dict] = []
    for row in rows:
        if product and row["componentcode"] != product:
            continue
        if traycode and row["traycode"] != traycode:
            continue
        if fixturecode and row["fixturecode"] != fixturecode:
            continue
        if isfinalreport and row["isfinalreport"].lower() != isfinalreport.lower():
            continue
        if board_status:
            is_final = row["isfinalreport"].lower() == TRUE_TEXT
            if board_status == BOARD_NORMAL and (row["result"] != RESULT_PASS or is_final):
                continue
            if board_status == BOARD_LOCK and row["result"] != RESULT_FAIL:
                continue
            if board_status == "final" and not is_final:
                continue
        filtered.append(row)
    filtered.sort(key=lambda row: (row["testexecutetime"], row["id"]), reverse=True)
    return filtered[:limit]
