"""用例：MES V1.3 整单测试结果上报。

入库写入 TestRecord（整单主表）与 TestRecordDetail（明细子表），
通过 RecordId 关联；幂等键 TestNo 在主表唯一。
"""

from __future__ import annotations

import time
from datetime import datetime

from sqlalchemy import select

from .. import config, db, engine as eg
from ..constants import MISSING_TRAYCODE, is_missing_traycode
from ..constants import (
    BOARD_FINAL,
    BOARD_LOCK,
    BOARD_NORMAL,
    DETAIL_RESULT_FAIL,
    DETAIL_RESULT_PASS,
    FINAL_REPORT_FALSE,
    FINAL_REPORT_TRUE,
    NEXT_LOCK,
    RESULT_FAIL,
    RESULT_PASS,
)
from ..repositories import (
    active_product_repo,
    flow_store,
    product_flow_store,
    report_repo,
    report_route,
    runtime_state,
    workpiece_repo,
)
from ..repositories.base import (
    with_conn,
)


class UploadValidationError(Exception):
    """请求数据不合法（对应业务码 40001/40002）。"""


class UploadConflictError(Exception):
    """重复提交但内容冲突（对应业务码 409）。"""


def _parse_testexecutetime(text: str) -> datetime:
    """解析 yyyy/M/d HH:mm:ss.SSS；供将来按测试时间统计使用。"""
    for fmt in ("%Y/%m/%d %H:%M:%S.%f", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=config.timezone())
        except ValueError:
            continue
    raise UploadValidationError(f"testexecutetime 格式不合法：{text}")


def _duration_seconds(text: str) -> int:
    """解析 HH:mm:ss.SSS 为整秒。"""
    try:
        parts = text.split(":")
        h, m = int(parts[0]), int(parts[1])
        sec = float(parts[2])
        return max(0, int(h * 3600 + m * 60 + sec))
    except (ValueError, IndexError):
        return 0


def execute(
    *,
    payload: dict,
    headers: dict,
    report_one,
) -> dict:
    """整单入库（主子表）+ 汇总维护；同一 request_id 重复提交幂等。"""
    barcode = payload["barcode"].strip()
    devicecode = payload["devicecode"].strip()
    runtime_state.clear_testing(devicecode)
    fixturecode = str(payload.get("fixturecode") or "/").strip() or "/"
    testunit_raw = str(payload.get("testunit") or "").strip()
    if testunit_raw == "/":
        testunit = None
    else:
        try:
            testunit = int(testunit_raw) if testunit_raw else None
        except ValueError as exc:
            raise UploadValidationError(f"testunit 不合法：{testunit_raw}") from exc
        if testunit is not None and testunit <= 0:
            raise UploadValidationError(f"testunit 必须为正整数或 /：{testunit_raw}")
    request_id = "|".join([
        barcode,
        payload["testexecutetime"].strip(),
        devicecode,
        payload["testlongtime"].strip(),
    ])
    result = payload["result"].strip().upper()
    if result not in (RESULT_PASS, RESULT_FAIL):
        raise UploadValidationError(f"result 只能是 {RESULT_PASS} 或 {RESULT_FAIL}")
    is_final_report = str(
        payload.get("isfinalreport") or FINAL_REPORT_FALSE
    ).strip().lower()
    if is_final_report not in (FINAL_REPORT_TRUE, FINAL_REPORT_FALSE):
        raise UploadValidationError(
            f"isfinalreport 只能是 {FINAL_REPORT_TRUE} 或 {FINAL_REPORT_FALSE}"
        )
    details = payload["details"]
    if not details:
        raise UploadValidationError("details 不得为空")
    for d in details:
        if d["TestResult"] not in (DETAIL_RESULT_PASS, DETAIL_RESULT_FAIL):
            raise UploadValidationError(f"明细 TestResult 不合法：{d['TestResult']}")

    # 幂等：主表按 request_id 查
    with with_conn() as conn:
        existing = report_repo.get_by_request_id(conn, request_id)
    if existing is not None:
        raise UploadValidationError("测试报告重复")

    # 严格解析：业务编号必须能反查到内部代理键；快照为 "/" 时视为无值，跳过反查。
    def _lookup_required(conn, table, code_field: str, code: str, label: str):
        code = str(code or "").strip()
        if code == "/":
            return None
        row = conn.execute(select(table.c.id).where(table.c[code_field] == code)).fetchone()
        if row is None:
            raise UploadValidationError(f"{label} 未注册：{code}")
        return int(row["id"])

    with with_conn() as conn:
        component_id = _lookup_required(conn, eg.components, "component_code", payload["componentcode"], "componentcode")
        if component_id is None:
            raise UploadValidationError("componentcode 不能为 /")
        device_id_internal = _lookup_required(conn, eg.devices, "device_code", devicecode, "devicecode")
        if device_id_internal is None:
            raise UploadValidationError("devicecode 不能为 /")
        needle_bed_id = _lookup_required(conn, eg.needle_beds, "needle_bed_code", fixturecode, "fixturecode")

        program_name_raw = str(payload["programname"] or "").strip()
        program_version_raw = str(payload["programversion"] or "").strip()
        program_version_id = None
        if program_name_raw != "/" and program_version_raw != "/":
            program = conn.execute(
                select(eg.programs).where(eg.programs.c.program_name == program_name_raw)
            ).fetchone()
            if program is None:
                raise UploadValidationError(f"programname 未注册：{program_name_raw}")
            program_version = conn.execute(
                select(eg.program_versions.c.id).where(
                    eg.program_versions.c.program_id == int(program["id"] if "id" in program else program["program_code"]),
                    eg.program_versions.c.program_version == program_version_raw,
                )
            ).fetchone()
            if program_version is None:
                raise UploadValidationError(f"programversion 未注册：{program_name_raw} {program_version_raw}")
            program_version_id = int(program_version["id"])

    resolved_component_id = component_id
    resolved_device_id = device_id_internal
    resolved_needle_bed_id = needle_bed_id
    resolved_program_version_id = program_version_id

    duration = _duration_seconds(payload["testlongtime"])
    now_ts = int(time.time())
    active = None
    from ..repositories import workpiece_checkin_repo

    with with_conn() as flow_conn:
        active = workpiece_checkin_repo.find_active_product(flow_conn, barcode)
        process_code = str((active or {}).get("process_code") or "")
        current_step = str((active or {}).get("current_step") or "")
        if not current_step:
            overview = flow_store.get_overview_by_barcode(barcode, conn=flow_conn) or {}
            process_code = process_code or str(overview.get("process_code") or "")
            current_step = str(overview.get("current_step") or "")
        step_info = None
        if process_code and current_step:
            route = workpiece_checkin_repo.find_process_route(flow_conn, process_code, current_step)
            if route is not None:
                step_info = {
                    "step_no": current_step,
                    "step_name": f"{process_code}-{current_step}",
                    "success_next_step": str(route.get("success_next_step") or ""),
                    "fail_next_step": str(route.get("fail_next_step") or NEXT_LOCK),
                }
        if not process_code:
            process = workpiece_checkin_repo.find_process_for_product(
                flow_conn, payload["componentcode"]
            )
            process_code = str((process or {}).get("process_code") or "")
        if not current_step and process_code:
            current_step = workpiece_checkin_repo.find_first_step(flow_conn, process_code)
        if step_info is None and process_code and current_step:
            route = workpiece_checkin_repo.find_process_route(flow_conn, process_code, current_step)
            if route is not None:
                step_info = {
                    "step_no": current_step,
                    "step_name": f"{process_code}-{current_step}",
                    "success_next_step": str(route.get("success_next_step") or ""),
                    "fail_next_step": str(route.get("fail_next_step") or NEXT_LOCK),
                }
    traycode = str((active or {}).get("traycode") or MISSING_TRAYCODE)
    step_no = str(step_info["step_no"]) if step_info else ""
    if not step_no:
        step_no = current_step

    with with_conn() as conn:
        resolved_process_id = _lookup_required(conn, eg.processes, "process_code", process_code, "process_code")
        resolved_step_id = _lookup_required(conn, eg.steps, "step_no", step_no, "step_no")

    # 复测判定：同一条码已有测试记录即为复测
    with with_conn() as conn:
        is_retest = report_repo.has_barcode(conn, barcode)

    # 每条明细作为一条内部结果上报（保留原有可信性/联锁链路）
    for detail in details:
        report_one(
            workpiece=barcode,
            device_id=devicecode,
            test_item=detail["TestItem"],
            result=RESULT_PASS if detail["TestResult"] == DETAIL_RESULT_PASS else RESULT_FAIL,
            measured_value=detail["MeasureValue"],
            # V1.3 协议没有 SHA256 字段；可信性判定改用设备此前通过
            # /api/program/status 上报的指纹，避免“只有版本没有校验和”被误判为不可信。
            program_version=None,
            program_sha256=None,
            product=payload["componentcode"],
            tested_at=_parse_testexecutetime(payload["testexecutetime"]).isoformat(),
        )

    # 写主子表
    report = {
        "request_id": request_id,
        "barcode": barcode,
        "componentcode": payload["componentcode"],
            "component_id": resolved_component_id,
        "devicecode": devicecode,
        "device_id": resolved_device_id,
        "fixturecode": fixturecode,
        "needle_bed_id": resolved_needle_bed_id,
        "program_version_id": resolved_program_version_id,
        "testunit": testunit,
        "programname": payload["programname"],
        "programversion": payload["programversion"],
        "testexecutetime": payload["testexecutetime"],
        "testlongtime": payload["testlongtime"],
        "result": result,
        "isfinalreport": is_final_report,
        "step_no": step_no,
        "process_code": process_code,
        "process_id": resolved_process_id,
        "step_id": resolved_step_id,
        "traycode": traycode,
        "created_at": db.utc_now_iso(),
    }
    detail_rows = [
        {
            "TestItem": d["TestItem"],
            "TestStep": d["TestStep"],
            "StandardValue": d["StandardValue"],
            "UpperValue": d["UpperValue"],
            "LowerValue": d["LowerValue"],
            "MeasureValue": d["MeasureValue"],
            "TestResult": d["TestResult"],
            "TestBeginTime": d["TestBeginTime"],
            "TestEndTime": d["TestEndTime"],
        }
        for d in details
    ]
    flow_status_now = db.utc_now_iso()
    with with_conn() as conn:
        test_record_id = report_repo.insert_report(
            conn, report=report, details=detail_rows
        )
        flow_store.refresh_overview_snapshot(conn, barcode=barcode)
        if step_info and is_final_report == FINAL_REPORT_TRUE:
            current_step = str(step_info["step_no"])
            next_step = (
                str(step_info.get("fail_next_step") or NEXT_LOCK)
                if result == RESULT_FAIL
                else str(step_info.get("success_next_step") or "")
            )
            board_status = (
                BOARD_LOCK
                if result == RESULT_FAIL
                else BOARD_FINAL
                if next_step == "END"
                else BOARD_NORMAL
            )
            effective_current_step = (
                next_step if board_status == BOARD_NORMAL and next_step else current_step
            )
            active_next_step = next_step
            if board_status == BOARD_NORMAL and effective_current_step:
                next_route = workpiece_checkin_repo.find_process_route(
                    conn, process_code, effective_current_step
                )
                if next_route is not None:
                    active_next_step = str(next_route.get("success_next_step") or "")
            flow_store.set_workpiece_status(
                conn,
                barcode,
                status=result,
                locked=(result == RESULT_FAIL),
                lock_reason=("测试失败" if result == RESULT_FAIL else None),
                lock_device_id=devicecode if result == RESULT_FAIL else None,
                now=flow_status_now,
            )
            flow_store.get_or_create_overview(
                conn,
                barcode=barcode,
                process_code=process_code,
                flow_status=(
                    "COMPLETED" if board_status == BOARD_FINAL
                    else "IN_PROCESS" if board_status == BOARD_NORMAL
                    else "OFFLINE" if board_status == BOARD_LOCK else "IN_PROCESS"
                ),
                current_step=effective_current_step,
                next_step=active_next_step,
                now=flow_status_now,
            )
            flow_store.append_route_log(
                conn,
                barcode=barcode,
                event_type="TEST_PASS" if result == RESULT_PASS else "TEST_FAIL",
                from_step=current_step,
                to_step=active_next_step or None,
                flow_status_after=(
                    "COMPLETED" if board_status == BOARD_FINAL
                    else "IN_PROCESS" if board_status == BOARD_NORMAL
                    else "OFFLINE"
                ),
                device_id=devicecode,
                test_record_id=test_record_id,
                note="test pass" if result == RESULT_PASS else "test fail",
                occurred_at=flow_status_now,
            )

    # 写产品流转库（当前状态 + 流转记录）
    if step_info and is_final_report == FINAL_REPORT_TRUE:
        active_product_repo.upsert({
            "barcode": barcode,
            "componentcode": payload["componentcode"],
            "component_id": resolved_component_id,
            "traycode": traycode,
            "tray_slot": str((active or {}).get("tray_slot") or "/"),
            "board_status": board_status,
            "process_code": str((active or {}).get("process_code") or ""),
            "current_step": effective_current_step,
            "next_step": active_next_step,
            "last_report_device": devicecode,
            "last_report_note": "test pass" if result == RESULT_PASS else "test fail",
            "updated_at": db.utc_now_iso(),
        })
        # 新版规则：工艺完成只更新流转状态，不等同物理下线；FAIL 也保留工序位置。

    return {
        "success": True,
        "workpiece": barcode,
        "devicecode": devicecode,
        "result": result,
        "retest": is_retest,
        "request_id": request_id,
    }
