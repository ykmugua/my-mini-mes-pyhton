"""测试数据看板监控设备配置接口。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from ....repositories import dashboard_device_repo

router = APIRouter(tags=["dashboard_devices"])


class DashboardDevicesIn(BaseModel):
    """看板监控设备整表配置。"""
    devices: list[dict[str, Any]] = []


@router.get("/api/ui/dashboard/devices")
def list_devices() -> list[dict]:
    """列出看板监控设备配置。"""
    return dashboard_device_repo.list_devices()


@router.put("/api/ui/dashboard/devices")
def save_devices(payload: DashboardDevicesIn) -> dict:
    """整表保存看板监控设备配置。"""
    rows = dashboard_device_repo.replace_devices(payload.devices)
    return {"count": len(rows)}


@router.patch("/api/ui/dashboard/devices/{device_id}/enabled")
def set_enabled(device_id: str, payload: dict) -> dict:
    """设置单个设备开启状态。"""
    enabled = dashboard_device_repo.set_enabled(device_id, bool(payload.get("enabled")))
    return {"device_id": device_id, "enabled": bool(payload.get("enabled")), "updated": enabled}
