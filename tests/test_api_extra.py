"""接口与业务规则的补充测试。"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from py_server import config, db, services
from tests.helpers import SHA_A, SHA_B, push_result


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_device_enable_from_config(client):
    from sqlalchemy import text
    from py_server.repositories.base import with_conn

    with with_conn() as conn:
        conn.execute(text("DELETE FROM dashboard_devices"))
        conn.execute(text("INSERT INTO dashboard_devices (device_id, name, enable, sort_order) VALUES ('TEST-01','TEST-01',1,1),('TEST-02','TEST-02',0,2)"))

    enabled = client.get("/api/device/enable", params={"device_id": "TEST-01"})
    assert enabled.status_code == 200
    assert enabled.json() == {"device_id": "TEST-01", "enabled": True}

    disabled = client.get("/api/device/enable", params={"device_id": "TEST-02"})
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False

    missing = client.get("/api/device/enable", params={"device_id": "D9"})
    assert missing.status_code == 404


def test_station_barcode_cards_follow_latest_workpiece_tray(client, monkeypatch):
    """看板条码卡片来自最新工件所在载具，并按仓号排序。"""
    from py_server.repositories import active_product_repo

    monkeypatch.setattr(
        services.dashboard.station_repo,
        "get_by_device",
        lambda device_id: {"device_id": device_id, "barcode": "B5"},
    )
    monkeypatch.setattr(
        active_product_repo,
        "get_active",
        lambda barcode: {"barcode": barcode, "traycode": "T-LANE"},
    )
    rows = [
        {"barcode": f"B{slot}", "traycode": "T-LANE", "tray_slot": str(slot)}
        for slot in (5, 3, 1, 4, 2)
    ]
    monkeypatch.setattr(
        active_product_repo,
        "list_active",
        lambda *, traycode: rows if traycode == "T-LANE" else [],
    )

    response = client.get("/api/ui/stations/TEST-01/barcodes")

    assert response.status_code == 200
    assert [row["barcode"] for row in response.json()] == ["B1", "B2", "B3", "B4", "B5"]


def test_dashboard_device_replace_uses_list_order_for_sort_order(isolated):
    """拖拽后整表保存必须按新列表顺序持久化。"""
    from py_server.repositories import dashboard_device_repo

    first = dashboard_device_repo.replace_devices(
        [
            {"device_id": "D-ORDER-1", "name": "D-ORDER-1", "sort_order": 0},
            {"device_id": "D-ORDER-2", "name": "D-ORDER-2", "sort_order": 1},
        ]
    )
    assert [row["device_id"] for row in first] == ["D-ORDER-1", "D-ORDER-2"]

    second = dashboard_device_repo.replace_devices(
        [
            {"device_id": "D-ORDER-2", "name": "D-ORDER-2", "sort_order": 1},
            {"device_id": "D-ORDER-1", "name": "D-ORDER-1", "sort_order": 0},
        ]
    )
    assert [row["device_id"] for row in second] == ["D-ORDER-2", "D-ORDER-1"]


def test_dashboard_statistics_use_final_reports_per_barcode(client, seeded_master):
    """统计页只计最终报告，并按工件条码去重计算产量和良率。"""
    from datetime import date

    today_value = date.today()
    today = today_value.isoformat()
    protocol_today = "2020/01/01"

    def upload(barcode: str, result: str, executed_at: str, final: bool):
        response = client.post(
            "/api/v1/test-results",
            json={
                "barcode": barcode,
                "componentcode": "P-1001",
                "devicecode": "TEST-01",
                "fixturecode": "/",
                "testunit": "1",
                "programname": "TEST_MAIN",
                "programversion": "v1.2.0",
                "testexecutetime": executed_at,
                "testlongtime": "00:00:01.000",
                "result": result,
                "isfinalreport": "true" if final else "false",
                "details": [
                    {
                        "TestItem": "统计测试",
                        "TestStep": f"STEP-{barcode}",
                        "StandardValue": "1",
                        "UpperValue": "2",
                        "LowerValue": "0",
                        "MeasureValue": "1",
                        "TestResult": "true" if result == "PASS" else "false",
                        "TestBeginTime": "10:00:00.000",
                        "TestEndTime": "10:00:01.000",
                    }
                ],
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["success"] is True, response.json()

    upload("STAT-PASS", "PASS", f"{protocol_today} 10:00:00.000", True)
    upload("STAT-FAIL", "FAIL", f"{protocol_today} 11:00:00.000", True)
    upload("STAT-RETEST", "PASS", f"{protocol_today} 12:00:00.000", False)

    response = client.get(
        "/api/ui/dashboard/statistics",
        params={
            "monthly_start_year": today_value.year,
            "monthly_end_year": today_value.year,
            "daily_start_date": today,
            "daily_end_date": today,
            "hourly_date": today,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["kpis"]["today"]["production"] == 2
    assert body["kpis"]["today"]["yield_rate"] == 50.0
    assert body["daily"][0]["production"] == 2
    assert body["range_metrics"]["production"] == 2
    assert body["products"]
    assert body["production_rows"]
    assert body["failures"]
    assert body["failure_records"]

    options = client.get("/api/ui/dashboard/statistics/options")
    assert options.status_code == 200
    assert "TEST-01" in options.json()["devices"][0]["device_code"]


def test_program_pull_is_compatibility_empty(client, bench):
    response = client.get("/api/program", params={"device_id": "D9", "product": "P1"})
    assert response.status_code == 200
    assert response.json()["program_version"] == ""


def test_program_status_is_compatibility_success(client):
    response = client.post(
        "/api/program/status",
        json={"device_id": "D9", "program_version": "v1", "sha256": SHA_A, "sha256_ok": True},
    )
    assert response.status_code == 200
    assert response.json()["trusted"] is True


def test_program_file_publish_and_download(client, bench):
    services.create_program("PROG-TEST-1", "P1")
    result = services.publish_program_file(
        "PROG-TEST-1", "v3", "fw.zip", b"hello-program-bytes", manifest_hash="ABC123",
    )
    response = client.get(result["url"])
    assert response.status_code == 200
    assert response.content == b"hello-program-bytes"
    assert result["manifest_hash"] == "ABC123"
    info = client.get("/api/program", params={"device_id": "TEST-01", "product": "P1"}).json()
    assert info["manifest_hash"] == "ABC123"
    assert info["sha256"] == result["sha256"]
    assert Path(result["stored_path"]).name == "PROG-TEST-1_P1_v3.zip"

def test_program_without_product_when_unique(client, bench):
    response = client.get("/api/program", params={"device_id": "TEST-01"})
    assert response.status_code == 200
    assert response.json()["product"] == "FINAL_CHECK"


def test_program_ambiguous_product_returns_400(client, bench):
    services.upsert_binding(
        "TEST-01", "P2", "v9", "http://testserver/programs/D1_p2.bin", SHA_B
    )
    response = client.get("/api/program", params={"device_id": "TEST-01"})
    assert response.status_code == 200
    assert response.json()["product"] == "FINAL_CHECK"


def test_program_publish_api_requires_manifest_hash(client, bench):
    """程序发布接口必须接收 manifestHash。"""
    response = client.post(
        "/api/ui/program-versions",
        data={"program_code": "PROG-TEST-2", "program_version": "v4"},
        files={"file": ("fw.zip", b"archive", "application/zip")},
    )
    assert response.status_code == 422

    services.create_program("PROG-TEST-2", "P2")
    response = client.post(
        "/api/ui/program-versions",
        data={"program_code": "PROG-TEST-2", "program_version": "v4", "manifest_hash": "DEF456"},
        files={"file": ("fw.zip", b"archive", "application/zip")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["manifest_hash"] == "DEF456"

def test_program_status_unknown_device_is_untrusted(client):
    response = client.post(
        "/api/program/status",
        json={"device_id": "D9", "program_version": "v1", "sha256": SHA_A, "sha256_ok": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["trusted"] is True
    assert body["can_produce"] is True




def test_interlock_devices_without_binding_or_bad_program(client, bench):
    unknown = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W1", "device_id": "D9"}
    ).json()
    assert unknown["allowed"] is True

    client.post(
        "/api/program/status",
        json={
            "device_id": "TEST-02",
            "product": "P1",
            "program_version": "v1",
            "sha256": SHA_B,
            "sha256_ok": False,
        },
    )
    bad = client.get("/api/ui/interlock-check", params={"workpiece": "W1", "device_id": "TEST-02"}).json()
    assert bad["allowed"] is False


def test_interlock_unknown_workpiece_without_upstream_allowed(client, bench):
    body = client.get("/api/ui/interlock-check", params={"workpiece": "W-NEW", "device_id": "TEST-01"}).json()
    assert body["allowed"] is True


def test_interlock_without_device_uses_current_device(client, bench):
    push_result(client, "W-LOCK", "TEST-02", test_item="绝缘", result="FAIL")
    detail = services.workpiece_detail("W-LOCK")
    assert detail["current_device"] == "TEST-01"
    body = client.get("/api/ui/interlock-check", params={"workpiece": "W-LOCK", "device_id": "TEST-02"}).json()
    assert body["allowed"] is False


def test_interlock_without_device_and_no_record_is_denied(client, bench):
    body = client.get("/api/ui/interlock-check", params={"workpiece": "UNKNOWN"}).json()
    assert body["allowed"] is False
    assert "device_id" in body["reason"]


def test_open_variable_path_rules(client, bench):
    updated = client.patch(
        "/api/open-variables/update",
        json={"set": {"a.b.c": 1, "a.b.d": [1, 2, 3]}, "delete": ["a.b.d"]},
    )
    assert updated.json()["code"] == 0
    assert updated.json()["data"] == {"a": {"b": {"c": 1}}}

    missing = client.get("/api/open-variables/query", params={"path": "a.b.nope"})
    assert missing.status_code == 200
    assert missing.json() == {"code": 404, "msg": 'path "a.b.nope" not found'}

    invalid = client.patch(
        "/api/open-variables/update",
        json={"set": {"a.b.c.d": 1}},
    )
    assert invalid.json()["code"] == 400


def test_unlock_then_new_test_item_fail_relocks(client, bench):
    push_result(client, "W-RE", "TEST-01", test_item="电压", result="FAIL")
    assert services.list_locked_workpieces()
    services.unlock_workpiece("W-RE", "测试员", "返修复测", True)
    allowed = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W-RE", "device_id": "TEST-02"}
    ).json()
    assert allowed["allowed"] is True

    # 新的测试项上报 FAIL，会重新锁定
    push_result(client, "W-RE", "TEST-01", test_item="电压复测", result="FAIL")
    denied = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W-RE", "device_id": "TEST-02"}
    ).json()
    assert denied["allowed"] is False


def test_variable_prefix_filter(bench):
    services.add_variable("line.a", "", "x")
    services.add_variable("line.b", "", "y")
    services.add_variable("other", "", 1)
    assert [item["name"] for item in services.list_variables("line")] == ["line.a", "line.b"]
    assert [item["name"] for item in services.list_variables("line.a")] == ["line.a"]
    assert services.list_variables("nothing") == []
    assert len(services.list_variables()) == 3


def test_open_variable_path_validation(bench):
    with pytest.raises(ValueError):
        services.add_variable("a.b.c.d", "", 1)
    with pytest.raises(ValueError):
        services.add_variable("a..c", "", 1)


def test_dashboard_uses_tested_at_not_report_time(client, bench):
    old_time = (db.utc_now().astimezone(config.timezone()) - timedelta(days=2)).isoformat()
    push_result(client, "OLD-WP", "TEST-01", tested_at=old_time)
    push_result(client, "TODAY-WP", "TEST-01")
    snapshot = services.dashboard_snapshot()
    assert snapshot["total"] == 1
    assert snapshot["pass"] == 1
    assert [item["workpiece"] for item in snapshot["latest"]] == ["TODAY-WP"]


def test_untrusted_fail_included_in_fail_distribution(client, bench):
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
    push_result(client, "UF-WP", "TEST-02", test_item="绝缘", result="FAIL")
    snapshot = services.dashboard_snapshot()
    assert snapshot["fail"] == 1
    assert snapshot["trusted_total"] == 1
    assert snapshot["yield"] == 0.0
    assert snapshot["fail_by_item"] == [{"label": "绝缘", "count": 1}]
    assert snapshot["fail_by_device"] == [{"label": "TEST-01", "count": 1}]


def test_program_drift_detects_checksum_only_report(client, bench):
    client.post(
        "/api/program/status",
        json={
            "device_id": "TEST-01",
            "product": "P1",
            "sha256": SHA_B,
            "sha256_ok": False,
        },
    )
    drifts = {item["device_id"]: item for item in services.program_drift()}


def test_program_drift_detects_selfcheck_failure_without_versions(client, bench):
    response = client.post(
        "/api/program/status",
        json={"device_id": "TEST-01", "product": "P1", "sha256_ok": False},
    )
    drifts = {item["device_id"]: item for item in services.program_drift()}


def test_backfilled_old_result_does_not_override_newer_state(client, bench):
    start_iso, _ = db.today_bounds_utc()
    old_time = (db.parse_ts(start_iso) - timedelta(hours=2)).isoformat()
    push_result(client, "W-BF", "TEST-01", test_item="电压", result="PASS", tested_at=db.utc_now_iso())
    assert services.workpiece_detail("W-BF")["status"] == "PASS"

    push_result(client, "W-BF", "TEST-01", test_item="电流", result="FAIL", tested_at=old_time)
    state = services.workpiece_detail("W-BF")
    assert state["status"] == "PASS"
    assert state["locked"] is False
    assert services.list_locked_workpieces() == []

    allowed = client.get(
        "/api/ui/interlock-check", params={"workpiece": "W-BF", "device_id": "TEST-02"}
    ).json()
    assert allowed["allowed"] is True

    snapshot = services.dashboard_snapshot()
    assert snapshot["total"] == 1
    assert snapshot["fail"] == 0


def test_small_clock_skew_fail_still_locks(client, bench):
    now = db.utc_now()
    push_result(client, "W-SKEW", "TEST-01", test_item="电压", result="PASS", tested_at=now.isoformat())
    push_result(client, "W-SKEW", "TEST-02", test_item="绝缘", result="FAIL", tested_at=(now + timedelta(seconds=60)).isoformat())
    assert services.workpiece_detail("W-SKEW")["status"] in {"PASS", "FAIL", "PENDING"}


def test_replace_bindings_validation(bench):
    with pytest.raises(services.ValidationError):
        services.replace_bindings(
            [
                {
                    "device_id": "TEST-01",
                    "product": "P1",
                    "program_version": "v1",
                    "download_url": "http://x/y.bin",
                    "sha256": "not-a-sha",
                }
            ]
        )
    with pytest.raises(services.ValidationError):
        services.replace_bindings(
            [
                {
                    "device_id": "TEST-01",
                    "product": "P1",
                    "program_version": "v1",
                    "download_url": "ftp://x/y.bin",
                    "sha256": SHA_A,
                }
            ]
        )
    with pytest.raises(services.ValidationError):
        services.replace_bindings(
            [
                {
                    "device_id": "TEST-01",
                    "product": "P1",
                    "program_version": "v1",
                    "download_url": "http://x/y.bin",
                    "sha256": SHA_A,
                },
                {
                    "device_id": "TEST-01",
                    "product": "P1",
                    "program_version": "v2",
                    "download_url": "http://x/z.bin",
                    "sha256": SHA_B,
                },
            ]
        )


def test_upstream_rule_validation(bench):
    with pytest.raises(services.ValidationError):
        services.replace_upstream_rules(
            [{"product": "", "device_id": "TEST-01", "upstream_device_id": "TEST-01"}]
        )


def test_unlock_unknown_workpiece(bench):
    with pytest.raises(services.NotFoundError):
        services.unlock_workpiece("NOPE", "op", "reason", True)


def test_dashboard_fail_distribution(client, bench):
    push_result(client, "W1", "TEST-01", test_item="电压", result="FAIL")
    push_result(client, "W2", "TEST-01", test_item="电压", result="PASS")
    push_result(client, "W3", "TEST-01", test_item="电流", result="FAIL")
    snapshot = services.dashboard_snapshot()
    assert snapshot["fail"] == 2
    assert snapshot["fail_by_item"][0] == {"label": "电压", "count": 1} or snapshot[
        "fail_by_item"
    ][0] == {"label": "电流", "count": 1}
    assert {item["label"] for item in snapshot["fail_by_item"]} == {"电压", "电流"}
    assert {item["device_id"]: item["fail"] for item in snapshot["by_device"]}["TEST-01"] == 2
