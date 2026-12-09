"""唯一的 HTTP 客户端：Streamlit 进程只通过它访问 FastAPI，不碰数据库。

失败降级：请求失败时返回上次成功数据 + 错误提示。
"""

from __future__ import annotations

from typing import Any

import httpx

from .. import config

TIMEOUT_SECONDS = 10.0


class ApiError(Exception):
    """HTTP 调用失败（超时、连接错误或 4xx/5xx）。"""


def base_url() -> str:
    """执行 base_url。"""
    return config.ui_api_base()


def _request(method: str, path: str, **kwargs) -> Any:
    # 测试模式：AppTest 无独立 FastAPI 进程时，允许用 TestClient 进程内转发。
    # 仍走 HTTP 语义（同一套接口与序列化），只是不做真实网络监听。
    """执行 request。"""
    import os

    if os.environ.get("MES_UI_INPROCESS") == "1":
        from fastapi.testclient import TestClient

        from ..api import app

        with TestClient(app) as tc:
            response = tc.request(method, path, **kwargs)
        if response.status_code >= 400:
            raise ApiError(f"接口 {method} {path} 失败（{response.status_code}）：{response.text}")
        return response.json() if response.content else None

    url = f"{base_url()}{path}"
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
            response = client.request(method, url, **kwargs)
    except httpx.HTTPError as exc:
        raise ApiError(f"无法连接接口服务 {url}：{exc}") from exc
    if response.status_code >= 400:
        detail = response.text
        try:
            detail = response.json().get("detail", detail)
        except ValueError:
            pass
        raise ApiError(f"接口 {method} {path} 失败（{response.status_code}）：{detail}")
    if response.status_code == 204:
        return None
    return response.json()


# -----------------------------------------------------------------------------
# 只读数据（带 session_state 降级）
# -----------------------------------------------------------------------------
def _cached_get(cache_key: str, path: str, params: dict | None = None) -> tuple[Any, str | None]:
    """返回 (data, error)。失败时返回上次成功数据并记录错误。"""
    import streamlit as st


    try:
        data = _request("GET", path, params=params)
        st.session_state[f"ui_cache_{cache_key}"] = data
        st.session_state.pop(f"ui_error_{cache_key}", None)
        return data, None
    except ApiError as exc:
        cached = st.session_state.get(f"ui_cache_{cache_key}")
        st.session_state[f"ui_error_{cache_key}"] = str(exc)
        return cached, str(exc)


def list_bindings() -> tuple[list[dict], str | None]:
    """列出bindings。"""
    return _cached_get("bindings", "/api/ui/bindings")


def program_drift() -> tuple[list[dict], str | None]:
    """执行 program_drift。"""
    return _cached_get("drift", "/api/ui/program/drift")


def list_program_pulls(limit: int = 30) -> tuple[list[dict], str | None]:
    """列出program_pulls。"""
    return _cached_get(f"pulls_{limit}", "/api/ui/program/pulls", {"limit": limit})


def list_program_status_logs(limit: int = 30) -> tuple[list[dict], str | None]:
    """列出program_status_logs。"""
    return _cached_get(f"status_logs_{limit}", "/api/ui/program/status-logs", {"limit": limit})


def list_locked_workpieces() -> tuple[list[dict], str | None]:
    """列出locked_workpieces。"""
    return _cached_get("locked", "/api/ui/workpieces/locked")


def list_unlock_logs(limit: int = 50) -> list[dict] | None:
    """列出unlock_logs。"""
    data, _ = _cached_get(f"unlock_logs_{limit}", "/api/ui/unlock-logs", {"limit": limit})
    return data


def list_upstream_rules() -> tuple[list[dict], str | None]:
    """列出upstream_rules。"""
    return _cached_get("upstream", "/api/ui/upstream")


def interlock_check(workpiece: str, device_id: str | None, product: str | None) -> dict:
    """执行 interlock_check。"""
    return _request(
        "GET",
        "/api/ui/interlock-check",
        params={"workpiece": workpiece, "device_id": device_id, "product": product},
    )


def list_devices() -> tuple[list[str], str | None]:
    """列出devices。"""
    return _cached_get("devices", "/api/ui/devices")


def dashboard_snapshot(device_filter: str | None = None) -> tuple[dict | None, str | None]:
    """执行 dashboard_snapshot。"""
    return _cached_get(
        f"dashboard_{device_filter or 'all'}",
        "/api/ui/dashboard",
        {"device": device_filter} if device_filter else None,
    )


def dashboard_statistics(
    *,
    monthly_start_year: int,
    monthly_end_year: int,
    daily_start_date: str,
    daily_end_date: str,
    hourly_date: str,
    process_code: str | None = None,
    component_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
) -> dict:
    """读取监控统计页数据。"""
    params = {
        "monthly_start_year": monthly_start_year,
        "monthly_end_year": monthly_end_year,
        "daily_start_date": daily_start_date,
        "daily_end_date": daily_end_date,
        "hourly_date": hourly_date,
    }
    for key, value in (
        ("process_code", process_code),
        ("component_code", component_code),
        ("step_no", step_no),
        ("device_code", device_code),
    ):
        if value:
            params[key] = value
    return _request("GET", "/api/ui/dashboard/statistics", params=params)


def dashboard_statistics_options() -> dict:
    """读取监控统计页筛选选项。"""
    return _request("GET", "/api/ui/dashboard/statistics/options")


def station_summary(device_id: str) -> dict | None:
    """通过 HTTP 读取单设备看板汇总。"""
    return _request("GET", f"/api/ui/stations/{device_id}")


def device_status(device_id: str) -> dict:
    """通过 HTTP 读取单设备看板卡片状态。"""
    return _request("GET", f"/api/ui/stations/{device_id}/status")


def station_barcode_cards(device_id: str) -> list[dict]:
    """通过 HTTP 读取单设备最新载具内的条码卡片。"""
    return _request("GET", f"/api/ui/stations/{device_id}/barcodes")


def dashboard_devices() -> list[dict]:
    """读取看板监控设备配置。"""
    return _request("GET", "/api/ui/dashboard/devices")


def save_dashboard_devices(devices: list[dict]) -> int:
    """整表保存看板监控设备配置。"""
    return _request("PUT", "/api/ui/dashboard/devices", json={"devices": devices})["count"]


def set_dashboard_device_enabled(device_id: str, enabled: bool) -> dict:
    """设置看板监控设备开启状态。"""
    return _request(
        "PATCH",
        f"/api/ui/dashboard/devices/{device_id}/enabled",
        json={"enabled": enabled},
    )


def station_fail_details(device_id: str, limit: int = 50) -> list[dict]:
    """通过 HTTP 读取单设备失败项明细。"""
    return _request("GET", f"/api/ui/stations/{device_id}/fail-details", params={"limit": limit})


def variables_tree(prefix: str = "") -> tuple[dict | None, str | None]:
    """执行 variables_tree。"""
    data, error = _cached_get(
        f"open_variables_tree_{prefix}",
        "/api/open-variables/query",
        {"path": prefix} if prefix else None,
    )
    if not data:
        return data, error
    return data.get("data"), error


def list_variables(prefix: str = "") -> tuple[list[dict], str | None]:
    """列出variables。"""
    data, _error = _cached_get("open_variables_rows", "/api/ui/open-variables")
    if not data or data.get("code") != 0:
        return [], _error
    rows = data.get("data") or []
    if prefix:
        rows = [row for row in rows if str(row.get("name") or "").startswith(prefix)]
    return rows, None


def get_variable(name: str) -> dict:
    """获取variable。"""
    return _request("GET", "/api/open-variables/query", params={"path": name})


# -----------------------------------------------------------------------------
# 写操作（不做降级：失败必须报错）
# -----------------------------------------------------------------------------
def replace_bindings(rows: list[dict]) -> int:
    """替换bindings。"""
    return _request("POST", "/api/ui/bindings", json={"rows": rows})["count"]


def create_program(
    program_code: str,
    program_name: str,
    enabled: bool = True,
    remark: str = "",
) -> dict:
    """新增程序主数据。"""
    return _request(
        "POST",
        "/api/ui/programs",
        data={
            "program_code": program_code,
            "program_name": program_name,
            "enabled": "true" if enabled else "false",
            "remark": remark,
        },
    )


def publish_program_version(
    program_code: str,
    program_version: str,
    manifest_hash: str,
    filename: str,
    content: bytes,
    version_description: str = "",
    enabled: bool = True,
) -> dict:
    """新增程序版本并上传文件。"""
    return _request(
        "POST",
        "/api/ui/program-versions",
        data={
            "program_code": program_code,
            "program_version": program_version,
            "manifest_hash": manifest_hash,
            "version_description": version_description,
            "enabled": "true" if enabled else "false",
        },
        files={"file": (filename, content)},
    )

def replace_upstream_rules(rows: list[dict]) -> int:
    """替换upstream_rules。"""
    return _request("POST", "/api/ui/upstream", json={"rows": rows})["count"]


def unlock_workpiece(workpiece: str, operator: str, reason: str, confirmed: bool, target_step: str | None = None, note: str | None = None) -> dict:
    """解锁workpiece。"""
    return _request(
        "POST",
        "/api/ui/unlock",
        json={
            "workpiece": workpiece, "operator": operator, "reason": reason,
            "target_step": target_step, "note": note, "confirmed": confirmed,
        },
    )


def add_variable(name: str, type_name: str, value: Any) -> dict:
    """执行 add_variable。"""
    return _request("PATCH", "/api/open-variables/update", json={"set": {name: value}})


def set_variable(name: str, value: Any, device_id: str) -> dict:
    """设置variable。"""
    return _request("PATCH", "/api/open-variables/update", json={"set": {name: value}})


def delete_variable(name: str) -> dict:
    """删除variable。"""
    return _request("PATCH", "/api/open-variables/update", json={"delete": [name]})


def rename_variable(old_name: str, new_name: str) -> dict:
    """执行 rename_variable。"""
    value = get_variable(old_name).get("data")
    return _request(
        "PATCH",
        "/api/open-variables/update",
        json={"set": {new_name: value}, "delete": [old_name]},
    )


def update_variable_def(name: str, *, type_name: str, value: Any) -> dict:
    """更新variable_def。"""
    return _request("PATCH", "/api/open-variables/update", json={"set": {name: value}})

# -----------------------------------------------------------------------------
# 主数据（app_pages 页面）
# -----------------------------------------------------------------------------
MASTER_KEYS = (
    "steps", "devices", "programs", "program_versions",
    "components", "processes", "process_routes", "process_step_resources",
)


def master_snapshot() -> tuple[dict, str | None]:
    """执行 master_snapshot。"""
    return _cached_get("master", "/api/ui/master")


def master_list(key: str) -> list[dict]:
    """执行 master_list。"""
    return _request("GET", f"/api/ui/master/{key}")


def master_save(key: str, rows: list[dict]) -> int:
    """执行 master_save。"""
    return _request("POST", f"/api/ui/master/{key}", json={"rows": rows})["count"]


def program_history(name: str) -> list[dict]:
    """执行 program_history。"""
    return _request("GET", "/api/ui/program-history", params={"name": name})


def delete_program_version(program_id: int) -> dict:
    """删除program_version。"""
    return _request("DELETE", f"/api/ui/program-version/{program_id}")


# -----------------------------------------------------------------------------
# 产品查询/追溯（只读；解绑用 unlock_workpiece）
# -----------------------------------------------------------------------------
def product_options() -> list[str]:
    """执行 product_options。"""
    return _request("GET", "/api/ui/product/options")


def query_workpieces(**params) -> list[dict]:
    """查询workpieces。"""
    return _request("GET", "/api/ui/product/workpieces", params=params)


def workpiece_detail(workpiece: str) -> dict:
    """执行 workpiece_detail。"""
    return _request("GET", f"/api/ui/product/workpiece/{workpiece}/detail")


def step_options() -> list[dict]:
    """执行 step_options。"""
    return _request("GET", "/api/ui/product/step-options")


def report_index(barcode: str | None = None, step_no: str | None = None) -> list[dict]:
    """上报index。"""
    params = {}
    if barcode:
        params["barcode"] = barcode
    if step_no:
        params["step_no"] = step_no
    return _request("GET", "/api/ui/product/report-index", params=params or None)


def report_filter_options() -> dict:
    """上报filter_options。"""
    return _request("GET", "/api/ui/product/report-filter-options")


def report_query(
    *,
    barcode: str | None = None,
    component_code: str | None = None,
    process_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
    fixture_code: str | None = None,
    result: str | None = None,
    is_final_report: str | None = None,
    quick_search: str | None = None,
    limit: int | None = None,
) -> list[dict]:
    """按业务快照字段查询测试报告。"""
    params = {}
    if barcode: params["barcode"] = barcode
    if component_code: params["component_code"] = component_code
    if process_code: params["process_code"] = process_code
    if step_no: params["step_no"] = step_no
    if device_code: params["device_code"] = device_code
    if fixture_code: params["fixture_code"] = fixture_code
    if result: params["result"] = result
    if is_final_report: params["is_final_report"] = is_final_report
    if quick_search: params["quick_search"] = quick_search
    if limit: params["limit"] = limit
    return _request("GET", "/api/ui/product/report-query", params=params or None)


def report_details(record_id: str | int, step_no: str | None = None) -> list[dict]:
    """按测试记录主键读取测试明细。"""
    params = {"record_id": record_id}
    if step_no:
        params["step_no"] = step_no
    return _request("GET", "/api/ui/product/report-details", params=params)


def product_flow_overview(
    barcode: str | None = None,
    component_code: str | None = None,
    tray_code: str | None = None,
    tray_slot: str | None = None,
    last_test_device_id: str | None = None,
    last_test_device_code: str | None = None,
    flow_status: str | None = None,
    current_step: str | None = None,
    process_code: str | None = None,
    quick_search: str | None = None,
) -> list[dict]:
    """执行 product_flow_overview。"""
    params = {}
    if barcode:
        params["barcode"] = barcode
    if component_code:
        params["component_code"] = component_code
    if tray_code:
        params["tray_code"] = tray_code
    if tray_slot:
        params["tray_slot"] = tray_slot
    if last_test_device_code:
        params["last_test_device_code"] = last_test_device_code
    elif last_test_device_id:
        params["last_test_device_id"] = last_test_device_id
    if flow_status:
        params["flow_status"] = flow_status
    if current_step:
        params["current_step"] = current_step
    if process_code:
        params["process_code"] = process_code
    if quick_search:
        params["quick_search"] = quick_search
    return _request("GET", "/api/ui/product/flow-overview", params=params or None)


def active_products(*, barcode: str | None = None, traycode: str | None = None) -> list[dict]:
    """读取当前在制产品表。"""
    params = {}
    if barcode:
        params["barcode"] = barcode
    if traycode:
        params["traycode"] = traycode
    return _request("GET", "/api/ui/product/active-products", params=params or None)


def product_flow_details(barcode: str) -> list[dict]:
    """执行 product_flow_details。"""
    return _request("GET", "/api/ui/product/flow-details", params={"barcode": barcode})


def delete_product_flow(barcode: str) -> dict:
    """删除product_flow。"""
    return _request("DELETE", "/api/ui/product/flow", params={"barcode": barcode})


def delete_tray_flow(traycode: str) -> dict:
    """删除tray_flow。"""
    return _request(
        "DELETE",
        "/api/ui/product/tray-flow",
        params={"traycode": traycode},
    )


def workpiece_history(workpiece: str) -> dict:
    """执行 workpiece_history。"""
    return _request("GET", f"/api/ui/product/workpiece/{workpiece}/history")


def product_route(component_code: str) -> dict:
    """执行 product_route。"""
    return _request("GET", f"/api/ui/product/route/{component_code}")


# -----------------------------------------------------------------------------
# 工位操作台
# -----------------------------------------------------------------------------
def login(username: str, password: str) -> dict:
    """登录 UI 账号。"""
    return _request("POST", "/api/ui/users/login", json={"username": username, "password": password})


def list_users() -> list[dict]:
    """列出账号。"""
    return _request("GET", "/api/ui/users")


def create_user(username: str, password: str, role: str, display_name: str = "") -> dict:
    """创建账号。"""
    return _request(
        "POST", "/api/ui/users",
        json={"username": username, "password": password, "role": role, "display_name": display_name},
    )


def delete_user(username: str) -> None:
    """删除账号。"""
    _request("DELETE", f"/api/ui/users/{username}")


def set_user_role(username: str, role: str) -> dict:
    """设置账号角色。"""
    return _request("PATCH", f"/api/ui/users/{username}/role", json={"role": role})


def set_user_password(username: str, password: str) -> None:
    """重置账号密码。"""
    _request("PATCH", f"/api/ui/users/{username}/password", json={"password": password})


def workbench_processes(component_code: str) -> list[dict]:
    """按产品型号列出启用工艺。"""
    return _request("GET", "/api/ui/workbench/processes", params={"product": component_code})


def workbench_recipe(component_code: str, process_code: str | None = None) -> dict:
    """执行 workbench_recipe。"""
    return _request(
        "GET",
        "/api/ui/workbench/recipe",
        params={"product": component_code, "process_code": process_code or ""},
    )


def manual_inbound(
    product: str,
    process_code: str | None,
    step_no: str,
    traycode: str | None,
    barcodes: list[str],
    operator: str,
    tray_slots: list[str] | None = None,
) -> dict:
    """执行 manual_inbound。"""
    return _request(
        "POST",
        "/api/ui/workbench/inbound",
        json={
            "product": product,
            "process_code": process_code,
            "step_no": step_no,
            "traycode": traycode,
            "barcodes": barcodes,
            "tray_slots": tray_slots or [],
            "operator": operator,
        },
    )


def workpiece_downline(barcode: str, operator: str, confirmed: bool) -> dict:
    """无载具工件下线。"""
    return _request(
        "POST",
        "/api/ui/workbench/workpiece-downline",
        json={"barcode": barcode, "operator": operator, "confirmed": confirmed},
    )


def unbind_tray(traycode: str, operator: str, confirmed: bool) -> dict:
    """执行 unbind_tray。"""
    return _request(
        "POST",
        "/api/ui/workbench/tray-unbind",
        json={
            "traycode": traycode,
            "operator": operator,
            "confirmed": confirmed,
        },
    )
