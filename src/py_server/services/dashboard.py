"""设备状态、看板汇总与统计查询。"""

from __future__ import annotations

from .. import config, constants, db
from ..application import device_status as _device_status_uc
from ..repositories import active_product_repo, device_heartbeat_repo, dashboard_repo, dashboard_statistics_repo, station_repo, upstream_repo
from datetime import date
from .common import NotFoundError, ValidationError, _clean_text


def device_enabled(device_id: str) -> dict:
    """查询设备开启状态；设备端只读取，不直接访问配置文件。"""
    device_id = _clean_text(device_id, "设备标识")
    from ..repositories import dashboard_device_repo

    enabled = dashboard_device_repo.is_enabled(device_id)
    if enabled is None:
        raise NotFoundError(f"设备 {device_id} 不在设备配置中")
    return {"device_id": device_id, "enabled": enabled}


def list_devices() -> list[str]:
    """列出devices。"""
    return upstream_repo.list_devices()


def station_summary(device_id: str) -> dict | None:
    """按设备读取看板汇总；供 UI 通过 HTTP 获取。"""
    return station_repo.get_by_device(device_id)


def station_barcode_cards(device_id: str) -> list[dict]:
    """读取设备最新工件所在载具的全部在制工件，作为看板条码卡片。"""
    device_id = _clean_text(device_id, "设备标识")
    summary = station_repo.get_by_device(device_id)
    if not summary:
        return []
    latest_barcode = str(summary.get("barcode") or "").strip()
    if not latest_barcode or latest_barcode == "无条码":
        return []
    latest_active = active_product_repo.get_active(latest_barcode)
    rows: list[dict] = []
    traycode = str((latest_active or {}).get("traycode") or "").strip()
    if traycode and traycode != "/":
        rows = active_product_repo.list_active(traycode=traycode)
    if not rows:
        rows = [latest_active] if latest_active else [{
            "barcode": latest_barcode,
            "traycode": "/",
            "tray_slot": "",
            "board_status": "",
            "current_step": "",
        }]
    if all(str(row.get("barcode") or "") != latest_barcode for row in rows):
        rows.insert(0, {
            "barcode": latest_barcode,
            "traycode": traycode or "/",
            "tray_slot": "",
            "board_status": "",
            "current_step": "",
        })

    def _sort_key(row: dict) -> tuple[int, str]:
        raw_slot = str(row.get("tray_slot") or "")
        slot = int(raw_slot) if raw_slot.isdigit() else 10**9
        return slot, str(row.get("barcode") or "")

    return [
        {
            "barcode": str(row.get("barcode") or ""),
            "traycode": str(row.get("traycode") or "/"),
            "tray_slot": str(row.get("tray_slot") or ""),
            "board_status": str(row.get("board_status") or ""),
            "current_step": str(row.get("current_step") or ""),
        }
        for row in sorted(rows, key=_sort_key)
        if str(row.get("barcode") or "").strip()
    ]


def device_status(device_id: str) -> dict:
    """按设备读取看板卡片显示状态；UI 通过 HTTP 获取。"""
    device_id = _clean_text(device_id, "设备标识")
    enabled = bool(device_enabled(device_id)["enabled"])
    summary = station_repo.get_by_device(device_id)
    summary = dict(summary or {})
    summary.setdefault("device_id", device_id)
    status = _device_status_uc.resolve_display_status(summary=summary, enabled=enabled)
    from ..repositories import runtime_state

    if runtime_state.testing_since(device_id) is not None:
        status["status"] = constants.DEVICE_STATUS_TESTING
        status["show_timer"] = True
    return status


def record_device_heartbeat(device_id: str) -> dict:
    """记录设备心跳。"""
    device_id = _clean_text(device_id, "设备标识")
    ts = device_heartbeat_repo.touch(device_id)
    return {"device_id": device_id, "last_seen_at": ts}


def record_test_start(*, device_id: str, workpiece: str | None = None) -> dict:
    """记录测试开始，将设备看板状态切换为测试中。"""
    device_id = _clean_text(device_id, "设备标识")
    from ..repositories import runtime_state

    device_heartbeat_repo.touch(device_id)
    now_ts = runtime_state.mark_testing(device_id)
    return {
        "device_id": device_id,
        "workpiece": (workpiece or "").strip() or None,
        "status": "测试中",
        "status_since": now_ts,
    }


def station_fail_details(device_id: str, limit: int = 50) -> list[dict]:
    """按设备读取失败项明细；供 UI 通过 HTTP 获取。"""
    return station_repo.list_fail_details(device_id, limit=limit)


def dashboard_snapshot(device_filter: str | None = None) -> dict:
    """执行 dashboard_snapshot。"""
    start, end = db.today_bounds_utc()
    device = (device_filter or "").strip() or None
    snap = dashboard_repo.snapshot(None, start=start, end=end, device=device)
    totals = snap["totals"]
    trusted = snap["trusted"]
    total = int(totals["total"])
    pass_count = int(totals["pass_count"])
    fail_count = int(totals["fail_count"])
    trusted_total = int(trusted["total"])
    trusted_pass = int(trusted["pass_count"])
    trusted_fail = int(trusted["fail_count"])
    tested = trusted_pass + trusted_fail
    by_device_rows: list[dict] = []
    for row in snap["by_device"]:
        passed = int(row["pass_count"] or 0)
        failed = int(row["fail_count"] or 0)
        count = passed + failed
        by_device_rows.append(
            {
                "device_id": row["device_id"],
                "total": count,
                "pass": passed,
                "fail": failed,
                "yield": (passed / count) if count else None,
            }
        )
    tz = config.timezone()
    now_local = db.utc_now().astimezone(tz)
    return {
        "date": db.format_time(now_local)[:10].replace("/", "/"),
        "window": snap["window"],
        "total": total,
        "pass": pass_count,
        "fail": fail_count,
        "trusted_total": trusted_total,
        "trusted_pass": trusted_pass,
        "trusted_fail": trusted_fail,
        "untrusted": int(snap["untrusted"]),
        "yield": (trusted_pass / tested) if tested else None,
        "by_device": by_device_rows,
        "fail_by_item": [
            {"label": row["label"], "count": int(row["count"])}
            for row in snap["fail_by_item"]
        ],
        "fail_by_device": [
            {"label": row["label"], "count": int(row["count"])}
            for row in snap["fail_by_device"]
        ],
        "latest": snap["latest"],
    }


def dashboard_statistics(
    *,
    monthly_start_year: int,
    monthly_end_year: int,
    daily_start_date: date,
    daily_end_date: date,
    hourly_date: date,
    process_code: str | None = None,
    component_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
) -> dict:
    """读取监控统计页数据。"""
    try:
        return dashboard_statistics_repo.statistics_snapshot(
            monthly_start_year=monthly_start_year,
            monthly_end_year=monthly_end_year,
            daily_start_date=daily_start_date,
            daily_end_date=daily_end_date,
            hourly_date=hourly_date,
            process_code=(process_code or "").strip() or None,
            component_code=(component_code or "").strip() or None,
            step_no=(step_no or "").strip() or None,
            device_code=(device_code or "").strip() or None,
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def dashboard_statistics_options() -> dict:
    """读取统计页下拉筛选选项。"""
    return dashboard_statistics_repo.statistics_options()
