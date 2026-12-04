"""7 条验收标准的自动化测试（对应需求文档第六节）。"""

from __future__ import annotations

import pytest

from py_server import db, services
from tests.helpers import SHA_A, SHA_B, push_result


def test_acceptance_1_program_pull_is_compatibility_empty(client, bench):
    """新版移除程序绑定；程序拉取接口只返回兼容空响应。"""
    response = client.get("/api/program", params={"device_id": "TEST-01", "product": "P1"})
    assert response.status_code == 200
    body = response.json()
    assert body["device_id"] == "TEST-01"
    assert body["product"] == "P1"
    assert body["program_version"] == ""


def test_acceptance_2_program_status_is_compatibility_success(client, bench):
    """新版不保存程序状态上报，接口仍返回兼容成功响应。"""
    response = client.post(
        "/api/program/status",
        json={
            "device_id": "TEST-01",
            "product": "P1",
            "program_version": "v0",
            "sha256": SHA_A,
            "sha256_ok": True,
        },
    )
    assert response.json()["trusted"] is True
    assert services.program_drift() == []


def test_acceptance_3_interlock_rules(client, bench):
    """前道无 PASS 拒绝；前道 PASS 后放行；FAIL 工件后续设备拦截。"""
    denied = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W1", "device_id": "TEST-02"}
    )
    assert denied.status_code == 200
    body = denied.json()
    assert body["allowed"] is False
    assert "TEST-01" in body["reason"]

    # 前道 D1 上报 PASS 后，D2 放行
    push_result(client, "W1", "TEST-01")
    allowed = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W1", "device_id": "TEST-02"}
    ).json()
    assert allowed["allowed"] is True

    # D2 上报 FAIL 后工件被锁定，后续 D3 查询被拒绝
    push_result(client, "W1", "TEST-02", test_item="绝缘", result="FAIL")
    locked = services.workpiece_detail("W1")
    assert locked["locked"] is True
    later = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W1", "device_id": "TEST-03"}
    ).json()
    assert later["allowed"] is False
    assert "FAIL" in later["reason"]

    # 从未通过前道的工件同样是拒绝
    later = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W-NO-PREV", "device_id": "TEST-02"}
    ).json()
    assert later["allowed"] is False
    assert "TEST-01" in later["reason"]


def test_acceptance_4_unlock_requires_reason_and_confirm(client, bench):
    """解锁必须填写原因并勾选确认；解锁后放行恢复，且留痕可查。"""
    push_result(client, "W2", "TEST-01", result="FAIL")

    with pytest.raises(services.ValidationError):
        services.unlock_workpiece("W2", "operator", "", True)
    with pytest.raises(services.ValidationError):
        services.unlock_workpiece("W2", "operator", "返修复测", False)
    with pytest.raises(services.ValidationError):
        services.unlock_workpiece("W2", "", "返修复测", True)

    result = services.unlock_workpiece("W2", "张工", "返修复测确认", True)
    assert result["locked"] is False
    assert result["status"] == "PENDING"

    allowed = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W2", "device_id": "TEST-02"}
    ).json()
    assert allowed["allowed"] is True

    logs = services.list_unlock_logs()
    assert len(logs) == 1
    assert logs[0]["workpiece"] == "W2"
    assert logs[0]["operator"] == "张工"
    assert logs[0]["reason"] == "返修复测确认"
    assert logs[0]["lock_reason"]

    with pytest.raises(services.ValidationError):
        services.unlock_workpiece("W2", "张工", "重复解锁", True)


def test_acceptance_5_dashboard_excludes_untrusted(client, bench):
    """看板统计今日数据，且校验和/版本不匹配的数据不计入合格率。"""
    push_result(client, "W1", "TEST-01")
    push_result(client, "W2", "TEST-01")

    # 让 D2 的程序状态与绑定不一致，之后上报的数据应标记为不可信
    client.post(
        "/api/program/status",
        json={
            "device_id": "TEST-02",
            "product": "P1",
            "program_version": "v0",
            "sha256": SHA_B,
            "sha256_ok": False,
        },
    )
    push_result(client, "W3", "TEST-02")
    state = services.workpiece_detail("W3")
    assert state["locked"] is False

    snapshot = services.dashboard_snapshot()
    assert snapshot["total"] == 3  # 总数包含全部上报
    assert snapshot["pass"] == 3
    assert snapshot["fail"] == 0
    assert snapshot["trusted_total"] == 3
    assert snapshot["untrusted"] == 0
    assert snapshot["yield"] == 1.0  # 合格率只统计可信数据
    assert [item["device_id"] for item in snapshot["by_device"]] == ["TEST-01"]

    d1 = services.dashboard_snapshot("TEST-01")
    assert d1["total"] == 3
    assert d1["trusted_total"] == 3
    assert d1["untrusted"] == 0
    assert d1["yield"] == 1.0


def test_acceptance_6_variables_roundtrip(client, bench):
    """新增变量后设备能读到初始值；设备写入后数据层/页面数据可见。"""
    created = services.add_variable("line_mode", "str", "AUTO")
    assert created["value"] == "AUTO"

    read = client.get("/api/variable/line_mode")
    assert read.status_code == 200
    assert read.json()["value"] == "AUTO"

    written = client.post(
        "/api/variable/line_mode",
        json={"value": "MANUAL", "device_id": "TEST-02"},
    )
    assert written.status_code == 200
    assert written.json()["value"] == "MANUAL"
    assert written.json()["last_device"] == "TEST-02"

    listed = services.list_variables()
    assert listed[0]["name"] == "line_mode"
    assert listed[0]["value"] == "MANUAL"

    with pytest.raises(services.ConflictError):
        services.add_variable("line_mode", "str", "other")
    with pytest.raises(services.ValidationError):
        services.add_variable("", "str", "x")


def test_acceptance_7_duplicate_report_is_rejected(client, bench):
    """相同业务防重键重复上报返回失败，不重复入库。"""
    payload_time = db.utc_now_iso()
    first = push_result(client, "W1", "TEST-01", tested_at=payload_time)
    assert first["success"] is True

    duplicate = client.post(
        "/api/v1/test-results",
        json={
            "barcode": "W1",
            "componentcode": "P-1001",
            "devicecode": "TEST-01",
            "fixturecode": "/",
            "testunit": "1",
            "programname": "TEST_MAIN",
            "programversion": "v1.2.0",
            "testexecutetime": db.to_iso(db.parse_ts(payload_time)),
            "testlongtime": "00:00:01.000",
            "result": "PASS",
            "isfinalreport": "false",
            "details": [{
                "TestItem": "电压", "TestStep": "电压", "StandardValue": "1.00",
                "UpperValue": "2.00", "LowerValue": "0.00", "MeasureValue": "1.0V",
                "TestResult": "true", "TestBeginTime": "10:00:00.000",
                "TestEndTime": "10:00:01.000",
            }],
        },
    ).json()
    assert duplicate["success"] is False
    assert duplicate["message"] == "测试报告上传失败：测试报告重复"

    assert services.dashboard_snapshot()["total"] == 1
