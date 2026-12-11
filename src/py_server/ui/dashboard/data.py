"""测试数据看板的数据读取与统计辅助。"""

from __future__ import annotations

import streamlit as st
from .. import client
from datetime import datetime


def _load_config_devices() -> list[dict]:
    """通过 FastAPI 读取看板监控设备配置。"""
    try:
        return list(client.dashboard_devices())
    except client.ApiError as exc:
        st.error(f"读取设备配置失败：{exc}")
        return []


def _save_config_devices(devices: list[dict]) -> None:
    """执行 save_config_devices。"""
    try:
        client.save_dashboard_devices(devices)
    except client.ApiError as exc:
        st.error(f"保存设备配置失败：{exc}")


def _set_device_enabled(device_id: str) -> None:
    """更新设备开启状态，保留其他配置项。"""
    enabled = bool(st.session_state.get(f"device_enabled_{device_id}", False))
    try:
        client.set_dashboard_device_enabled(device_id, enabled)
    except client.ApiError as exc:
        st.error(f"保存设备开启状态失败：{exc}")


def _registered_devices() -> list[dict]:
    """设备注册页的 devices 表（供"新增"下拉选择）。"""
    from .. import client

    try:
        return [d for d in client.master_list("devices") if d.get("enabled")]
    except Exception:
        return []


def _step_names() -> dict:
    """执行 step_names。"""
    from .. import client

    try:
        return {
            str(d["step_no"]): d.get("step_name") or str(d["step_no"])
            for d in client.master_list("steps")
        }
    except Exception:
        return {}


def _process_options() -> dict[str, str]:
    """按工艺配置返回工艺 label 到工艺号的映射。"""
    from .. import client

    try:
        snapshot = client.master_snapshot()[0] or {}
    except Exception:
        return {}
    options: dict[str, str] = {}
    for process in snapshot.get("processes", []) or []:
        if not process.get("enabled", True):
            continue
        code = str(process.get("process_code") or "")
        if not code:
            continue
        name = str(process.get("process_name") or code)
        options[f"{code} - {name}"] = code
    return dict(sorted(options.items()))


def _process_step_map(process_code: str) -> list[tuple[str, str]]:
    """返回指定工艺的工序列表：(工序号, 工序名)。"""
    from .. import client

    try:
        snapshot = client.master_snapshot()[0] or {}
    except Exception:
        return []
    step_names = {
        str(step.get("step_no")): str(
            step.get("step_name") or step.get("step_no") or ""
        )
        for step in snapshot.get("steps", [])
    }
    steps: list[tuple[str, str]] = []
    seen: set[str] = set()
    for route in snapshot.get("process_routes", []) or []:
        if str(route.get("process_code") or "") != process_code:
            continue
        step_no = str(route.get("step_no") or "")
        if not step_no or step_no in {"END", "LOCK"} or step_no in seen:
            continue
        seen.add(step_no)
        steps.append((step_no, step_names.get(step_no, step_no)))
    return steps


def _split_csv(value: object) -> list[str]:
    """拆分工艺资源中的逗号分隔字段。"""
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def _process_device_step_map(process_code: str) -> dict[str, tuple[str, str]]:
    """按工艺资源配置返回设备编号到 (工序号, 工序名) 的映射。"""
    from .. import client

    try:
        snapshot = client.master_snapshot()[0] or {}
    except Exception:
        return {}
    step_names = {
        str(step.get("step_no")): str(
            step.get("step_name") or step.get("step_no") or ""
        )
        for step in snapshot.get("steps", [])
    }
    devices = {
        str(device.get("device_id")): str(device.get("device_model") or "")
        for device in snapshot.get("devices", []) or []
    }
    result: dict[str, tuple[str, str]] = {}
    for resource in snapshot.get("process_step_resources", []) or []:
        if str(resource.get("process_code") or "") != process_code:
            continue
        step_no = str(resource.get("step_no") or "")
        if not step_no or step_no in {"END", "LOCK"}:
            continue
        models = set(_split_csv(resource.get("device_models")))
        if not models:
            continue
        step_name = step_names.get(step_no, step_no)
        for device_id, model in devices.items():
            if model in models:
                result[device_id] = (step_no, step_name)
    return result


def _read_summary(device_id: str) -> dict | None:
    """通过 HTTP 读取单设备汇总。"""
    try:
        return client.station_summary(device_id)
    except Exception as exc:
        st.error(f"读取看板汇总失败：{exc}")
        st.stop()


def _read_display_status(device_id: str) -> dict:
    """通过 HTTP 读取卡片显示状态。"""
    try:
        return client.device_status(device_id)
    except Exception as exc:
        st.error(f"读取设备状态失败：{exc}")
        return {"status": "离线", "elapsed": None, "show_timer": False}


def _read_station_barcode_cards(
    device_id: str, fallback_barcode: str = ""
) -> list[dict]:
    """读取设备当前载具内的条码卡片；接口失败时保留单条码兜底。"""
    try:
        return client.station_barcode_cards(device_id)
    except Exception:
        return [{"barcode": str(fallback_barcode or "None")}]


def _parse_stat_time(value) -> datetime | None:
    """解析统计时间；支持 datetime/date、YYYY-MM-DD HH:MM:SS 及报告里的斜杠格式。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    value = str(value).strip()
    if not value:
        return None
    for fmt in (
        "%Y/%m/%d %H:%M:%S.%f",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%Y-%m-%d %H:%M",
    ):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def _effective_stat_range():
    """设备页和工序页固定统计当天。"""
    end = datetime.now()
    return end.replace(hour=0, minute=0, second=0, microsecond=0), end


def _stats_for_range(
    device_id: str,
    start: datetime | None,
    end: datetime | None,
    step_no: str | None = None,
) -> dict:
    """按生效时间区间，从统一测试报告库 report_index 统计该设备的数据。"""
    records: list[dict] = []
    rows = client.report_index(None, step_no)
    for row in rows:
        if str(row.get("station") or "") == str(device_id):
            pass
        elif step_no and str(row.get("step_no") or "") == str(step_no):
            pass
        else:
            continue
        ts = _parse_stat_time(str(row.get("testexecutetime") or ""))
        if ts is None:
            continue
        if start is not None and ts < start:
            continue
        if end is not None and ts > end:
            continue
        records.append(
            {
                "barcode": str(row.get("barcode") or ""),
                "ts": ts,
                "failed": bool(str(row.get("failed_step") or "").strip()),
            }
        )

    total = len(records)
    fail = sum(1 for r in records if r["failed"])
    # 复测判定：同一条码在该设备内按时间排序，第一条 PASS 记一次通过，后续记复测通过
    by_barcode: dict[str, list[dict]] = {}
    for r in records:
        by_barcode.setdefault(r["barcode"], []).append(r)
    first_pass = 0
    retest_pass = 0
    for group in by_barcode.values():
        passes = [r for r in sorted(group, key=lambda x: x["ts"]) if not r["failed"]]
        if passes:
            first_pass += 1
            retest_pass += len(passes) - 1
    return {
        "total": total,
        "first_pass": first_pass,
        "retest_pass": retest_pass,
        "fail": fail,
    }


def _device_stats(device_id: str, applied) -> dict:
    """卡片测试数据统一来自统一库 test_records；时间区间为空时统计当天。"""
    keys = ("total", "first_pass", "retest_pass", "fail")
    start, end = applied
    if end is None:
        end = datetime.now()
    return {k: int(_stats_for_range(device_id, start, end).get(k) or 0) for k in keys}
