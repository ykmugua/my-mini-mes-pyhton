"""看板与设备清单路由。"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter

from ....services import dashboard as services

router = APIRouter(tags=["dashboard"])


@router.get("/api/ui/devices")
def ui_devices() -> list[str]:
    """执行 ui_devices。"""
    return services.list_devices()


@router.get("/api/ui/dashboard")
def ui_dashboard(device: str | None = None) -> dict:
    """执行 ui_dashboard。"""
    return services.dashboard_snapshot(device)


@router.get("/api/ui/dashboard/statistics")
def ui_dashboard_statistics(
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
    return services.dashboard_statistics(
        monthly_start_year=monthly_start_year,
        monthly_end_year=monthly_end_year,
        daily_start_date=daily_start_date,
        daily_end_date=daily_end_date,
        hourly_date=hourly_date,
        process_code=process_code,
        component_code=component_code,
        step_no=step_no,
        device_code=device_code,
    )


@router.get("/api/ui/dashboard/statistics/options")
def ui_dashboard_statistics_options() -> dict:
    """读取统计页下拉筛选选项。"""
    return services.dashboard_statistics_options()


@router.get("/api/ui/stations/{device_id}")
def ui_station_summary(device_id: str) -> dict | None:
    """按设备读取 station_summary 汇总。"""
    return services.station_summary(device_id)


@router.get("/api/ui/stations/{device_id}/status")
def ui_device_status(device_id: str) -> dict:
    """按设备读取看板卡片显示状态。"""
    return services.device_status(device_id)


@router.get("/api/ui/stations/{device_id}/barcodes")
def ui_station_barcode_cards(device_id: str) -> list[dict]:
    """按设备读取最新工件所在载具的条码卡片。"""
    return services.station_barcode_cards(device_id)


@router.get("/api/ui/stations/{device_id}/fail-details")
def ui_station_fail_details(device_id: str, limit: int = 50) -> list[dict]:
    """按设备读取失败项明细。"""
    return services.station_fail_details(device_id, limit=limit)
