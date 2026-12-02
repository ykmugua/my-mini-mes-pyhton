"""测试记录查询：新版字段结构，旧 UI 小写字段名映射。"""

from __future__ import annotations

import json
from typing import Any, Iterator

from .. import config, engine as eg
from ..constants import BOARD_LOCK, BOARD_NORMAL, RESULT_FAIL, RESULT_PASS, TRUE_TEXT
from . import master_data_repo, report_details_store


def report_engines() -> Iterator[tuple[str, Any]]:
    yield "", eg.get_engine()


def _json_list(value: Any) -> list[str]:
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
        return [str(item) for item in parsed] if isinstance(parsed, list) else []
    except (TypeError, ValueError):
        return []


def _record_to_row(record: dict[str, Any]) -> dict[str, Any]:
    failed = _json_list(record.get("fail_test_steps"))
    step_no = str(record.get("step_no") or "")
    if not step_no:
        matched = _step_for_station(str(record.get("station_code") or ""))
        step_no = matched[0] if matched else ""
    return {
        "test_no": record.get("test_no") or "",
        "id": record.get("id"),
        "barcode": record.get("barcode") or "",
        "product_model": record.get("product_model") or "",
        "component_code": record.get("component_code") or "",
        "process_code": record.get("process_code") or "",
        "step_no": step_no,
        "station_code": record.get("station_code") or "",
        "device_id": record.get("device_id") or "",
        "fixture_code": record.get("fixture_code") or "/",
        "tray_code": record.get("tray_code") or "/",
        "program_name": record.get("program_name") or "",
        "program_version": record.get("program_version") or "",
        "test_execute_time": record.get("test_execute_time") or "",
        "test_long_time": record.get("test_long_time") or 0,
        "result": record.get("result") or "",
        "is_final_report": str(record.get("is_final_report") or "false").lower(),
        "fail_count": int(record.get("fail_count") or 0),
        "fail_test_steps": failed,
        "create_time": record.get("create_time") or "",
        "source_table": "test_records",
        "record_id": record.get("id"),
    }


def _step_for_station(station: str) -> tuple[str, str]:
    """演示/历史报告没有工序列时，按工站映射工序。"""
    mapping = {"TEST-01": ("1", "S1"), "TEST-02": ("2", "S2"), "TEST-03": ("3", "S3")}
    return mapping.get(station, ("", ""))


def list_report_index(barcode: str | None = None, step_no: str | None = None) -> list[dict]:
    records = report_details_store.list_records(barcode=barcode)
    rows = [_record_to_row(record) for record in records]
    return [row for row in rows if not step_no or row["step_no"] == step_no]


def list_details(table: str, step_no: str | None = None) -> list[dict]:
    """table 是主表 id 的字符串。"""
    try:
        record_id = int(table)
    except (TypeError, ValueError):
        return []
    details = report_details_store.list_details(record_id)
    return [{
        "test_item": row.get("test_item") or "",
        "test_step": row.get("test_step") or "",
        "standard_value": row.get("standard_value") or "",
        "upper_value": row.get("upper_value") or "",
        "lower_value": row.get("lower_value") or "",
        "measure_value": row.get("measure_value") or "",
        "test_result": str(row.get("test_result") or "false").lower(),
        "test_begin_time": row.get("test_begin_time") or "",
        "test_end_time": row.get("test_end_time") or "",
    } for row in details]


def latest_traycodes() -> list[dict]:
    rows = report_details_store.list_records(limit=10000)
    latest: dict[str, tuple[str, int]] = {}
    for row in rows:
        barcode = str(row.get("barcode") or "")
        if not barcode:
            continue
        key = (str(row.get("tray_code") or "/"), int(row.get("id") or 0))
        if barcode not in latest or key[1] > latest[barcode][1]:
            latest[barcode] = key
    return [{"barcode": barcode, "tray_code": value[0]} for barcode, value in sorted(latest.items())]


def filter_options() -> dict:
    records = report_details_store.list_records(limit=10000)
    products = {str(r.get("component_code") or "") for r in records}
    barcodes = {str(r.get("barcode") or "") for r in records}
    traycodes = {str(r.get("tray_code") or "") for r in records}
    fixturecodes = {str(r.get("fixture_code") or "") for r in records}
    stations = {str(r.get("station_code") or "") for r in records}
    step_values = {str(r.get("step_no") or "") for r in records}
    for values in (products, barcodes, traycodes, fixturecodes, stations, step_values):
        values.discard("")
    step_names = {
        str(row.get("step_no") or ""): str(row.get("step_name") or "")
        for row in master_data_repo.list_steps()
    }
    steps = [
        {"step_no": step_no, "step_name": step_names.get(step_no, ""), "source_table": "test_records"}
        for step_no in sorted(set(step_names) | step_values) if step_no
    ]
    return {
        "component_codes": sorted(products), "barcodes": sorted(barcodes),
        "tray_codes": sorted(traycodes), "fixture_codes": sorted(fixturecodes),
        "station_codes": sorted(stations), "steps": steps,
    }


def query_reports(*, product: str | None = None, step_no: str | None = None,
                  barcode: str | None = None, traycode: str | None = None,
                  fixturecode: str | None = None, result: str | None = None,
                  board_status: str | None = None, isfinalreport: str | None = None,
                  last_report_device: str | None = None, limit: int = 200) -> list[dict]:
    records = report_details_store.list_records(barcode=barcode, station=last_report_device, result=result, limit=limit)
    rows = [_record_to_row(record) for record in records]
    filtered = []
    for row in rows:
        if step_no and row["step_no"] != step_no:
            continue
        if product and row["component_code"] != product:
            continue
        if traycode and row["tray_code"] != traycode:
            continue
        if fixturecode and row["fixture_code"] != fixturecode:
            continue
        if isfinalreport and row["is_final_report"].lower() != str(isfinalreport).lower():
            continue
        if board_status:
            is_final = row["is_final_report"] == "true"
            if board_status == BOARD_NORMAL and (row["result"] != RESULT_PASS or is_final):
                continue
            if board_status == BOARD_LOCK and row["result"] != RESULT_FAIL:
                continue
            if board_status == "final" and not is_final:
                continue
        filtered.append(row)
    filtered.sort(key=lambda row: (row["test_execute_time"], row["test_no"]), reverse=True)
    return filtered[:limit]
