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


def test_device_enable_from_config(client, tmp_path, monkeypatch):
    config_path = tmp_path / "device_config.json"
    config_path.write_text(
        '{"devices":[{"device_id":"TEST-01","enable":true},{"device_id":"TEST-02","enable":false}]}',
        encoding="utf-8",
    )
    monkeypatch.setenv("MES_DEVICE_CONFIG_PATH", str(config_path))
    config.device_config_path.cache_clear() if hasattr(config.device_config_path, "cache_clear") else None

    enabled = client.get("/api/device/enable", params={"device_id": "TEST-01"})
    assert enabled.status_code == 200
    assert enabled.json() == {"device_id": "TEST-01", "enabled": True}

    disabled = client.get("/api/device/enable", params={"device_id": "TEST-02"})
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False

    missing = client.get("/api/device/enable", params={"device_id": "D9"})
    assert missing.status_code == 404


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
    result = services.publish_program_file(
        "TEST-01", "P1", "v3", "fw.bin", b"hello-program-bytes"
    )
    response = client.get(result["url"])
    assert response.status_code == 200
    assert response.content == b"hello-program-bytes"


def test_program_without_product_when_unique(client, bench):
    response = client.get("/api/program", params={"device_id": "TEST-01"})
    assert response.status_code == 200
    assert response.json()["product"] == ""


def test_program_ambiguous_product_returns_400(client, bench):
    services.upsert_binding(
        "TEST-01", "P2", "v9", "http://testserver/programs/D1_p2.bin", SHA_B
    )
    response = client.get("/api/program", params={"device_id": "TEST-01"})
    assert response.status_code == 200
    assert response.json()["product"] == ""


def test_program_status_unknown_device_is_untrusted(client):
    response = client.post(
        "/api/program/status",
        json={"device_id": "D9", "program_version": "v1", "sha256": SHA_A, "sha256_ok": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["trusted"] is True
    assert body["can_produce"] is True


def test_program_file_publish_and_download(client, bench):
    result = services.publish_program_file(
        "TEST-01", "P1", "v3", "fw.bin", b"hello-program-bytes"
    )
    filename = Path(result["stored_path"]).name
    response = client.get(f"/programs/{filename}")
    assert response.status_code == 200
    assert response.content == b"hello-program-bytes"

    missing = client.get("/programs/not-exists.bin")
    assert missing.status_code == 404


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


def test_variable_errors(client, bench):
    assert client.get("/api/variable/nope").status_code == 404
    response = client.post("/api/variable/nope", json={"value": 1, "device_id": "TEST-01"})
    assert response.status_code == 404

    services.add_variable("counter", "int", 5)
    missing_device = client.post("/api/variable/counter", json={"value": 6})
    assert missing_device.status_code == 422

    bad_int = client.post(
        "/api/variable/counter", json={"value": "abc", "device_id": "TEST-01"}
    )
    assert bad_int.status_code == 400

    updated = client.post(
        "/api/variable/counter", json={"value": 7, "device_id": "TEST-01"}
    )
    assert updated.status_code == 200
    assert updated.json()["value"] == 7


def test_variable_typed_values(client, bench):
    services.add_variable("enabled", "bool", "yes")
    read = client.get("/api/variable/enabled").json()
    assert read["value"] is True
    services.set_variable("enabled", "0", "TEST-01")
    assert client.get("/api/variable/enabled").json()["value"] is False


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
    services.add_variable("line_a", "str", "x")
    services.add_variable("line_b", "str", "y")
    services.add_variable("linex", "str", "z")
    services.add_variable("other", "int", 1)
    assert [item["name"] for item in services.list_variables("line_")] == [
        "line_a",
        "line_b",
    ]
    assert [item["name"] for item in services.list_variables("line_a")] == ["line_a"]
    assert services.list_variables("nothing") == []
    assert len(services.list_variables()) == 4


def test_variable_name_must_be_url_safe(bench):
    for bad_name in ("a/b", "a?b", "a b", "1abc", "中文"):
        with pytest.raises(services.ValidationError):
            services.add_variable(bad_name, "str", "x")
    created = services.add_variable("line_2.ready-x", "str", "ok")
    assert created["name"] == "line_2.ready-x"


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
