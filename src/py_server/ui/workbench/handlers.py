"""工位操作台输入事件和提交回调。"""

from __future__ import annotations

import pandas as pd
import streamlit as st
from .. import client, common
from ..client import ApiError as ServiceError
from ...constants import MISSING_TRAYCODE
from .state import INBOUND_CAPACITY_KEY, INBOUND_ERROR_KEY, INBOUND_FOCUS_KEY, INBOUND_MESSAGE_KEY, INBOUND_STEP_NO_KEY, INBOUND_SUBMITTED_KEY, INBOUND_TOKEN_KEY, INBOUND_TRAY_KEY, TRAY_INPUT_KEY, UNBIND_PENDING_KEY, UNBIND_SCAN_KEY, UNBIND_TOKEN_KEY, UNLOCK_ERROR_KEY, UNLOCK_TOKEN_KEY, _barcode_keys, _text


def _eligible_products(
    products: list[dict],
    processes: list[dict],
) -> list[str]:
    """执行 eligible_products。"""
    enabled_process_components = {
        str(process.get("component_no") or "")
        for process in processes
        if bool(process.get("enabled"))
    }
    return [
        str(product["component_code"])
        for product in products
        if bool(product.get("enabled"))
        and str(product.get("component_code")) in enabled_process_components
    ]


def _bound_product_frame(rows: list[dict]) -> pd.DataFrame:
    """执行 bound_product_frame。"""
    return pd.DataFrame(
        [
            {
                "工件条码": row.get("barcode") or "",
                "当前工序": row.get("current_step") or "",
            }
            for row in rows
        ],
        columns=["工件条码", "当前工序"],
    )


def _handle_unbind_scan() -> None:
    """扫描载具号后记录待解绑载具。"""
    traycode = str(st.session_state.get(UNBIND_SCAN_KEY) or "").strip()
    st.session_state[UNBIND_SCAN_KEY] = ""
    if not traycode:
        return
    try:
        rows = client.active_products(traycode=traycode)
    except ServiceError as exc:
        st.session_state[UNBIND_PENDING_KEY] = ""
        st.error(f"读取载具绑定失败：{exc}")
        return
    if not rows:
        st.session_state[UNBIND_PENDING_KEY] = ""
        st.error(f"载具 {traycode} 当前没有绑定工件")
        return
    st.session_state[UNBIND_PENDING_KEY] = traycode
    st.session_state[UNBIND_TOKEN_KEY] = int(st.session_state.get(UNBIND_TOKEN_KEY, 0)) + 1


def _clear_unbind_pending() -> None:
    """关闭确认弹窗时清空待解绑托盘。"""
    st.session_state[UNBIND_PENDING_KEY] = ""


def _handle_tray_change(
    tray_input_key: str,
    trays: list[dict],
    allowed_models: list[str],
) -> None:
    """执行 handle_tray_change。"""
    value = str(st.session_state.get(tray_input_key) or "").strip()
    if not value:
        return
    tray = next(
        (
            item
            for item in trays
            if str(item.get("traycode") or "").casefold() == value.casefold()
        ),
        None,
    )
    if tray is None:
        st.session_state[INBOUND_ERROR_KEY] = f"载具 {value} 未注册"
        st.session_state[tray_input_key] = ""
        return
    if not bool(tray.get("enabled")):
        st.session_state[INBOUND_ERROR_KEY] = f"载具 {tray['traycode']} 已停用"
        st.session_state[tray_input_key] = ""
        return
    if _text(tray.get("tray_model")).casefold() not in {
        model.casefold() for model in allowed_models
    }:
        st.session_state[INBOUND_ERROR_KEY] = "该载具型号不在当前工艺允许范围内"
        st.session_state[tray_input_key] = ""
        return
    capacity = int(tray.get("capacity") or 0)
    if capacity <= 0:
        st.session_state[INBOUND_ERROR_KEY] = (
            f"载具 {tray['traycode']} 未配置有效载荷"
        )
        st.session_state[tray_input_key] = ""
        return
    actual_traycode = str(tray["traycode"])
    try:
        bound_rows = client.active_products(traycode=actual_traycode)
    except ServiceError as exc:
        st.session_state[INBOUND_ERROR_KEY] = f"检查载具占用失败：{exc}"
        st.session_state[tray_input_key] = ""
        return
    token = int(st.session_state.get(INBOUND_TOKEN_KEY, 0)) + 1
    st.session_state[INBOUND_TOKEN_KEY] = token
    st.session_state[INBOUND_TRAY_KEY] = actual_traycode
    st.session_state[INBOUND_CAPACITY_KEY] = capacity
    st.session_state[INBOUND_SUBMITTED_KEY] = False
    st.session_state.pop(INBOUND_ERROR_KEY, None)
    st.session_state.pop(INBOUND_MESSAGE_KEY, None)
    for row in bound_rows:
        slot_text = str(row.get("tray_slot") or "").strip()
        if not slot_text.isdigit():
            continue
        index = int(slot_text)
        if 1 <= index <= capacity:
            st.session_state[f"workbench_barcode_{token}_{index}"] = str(row.get("barcode") or "")
            st.session_state[f"workbench_barcode_enabled_{token}_{index}"] = False
    st.session_state[INBOUND_FOCUS_KEY] = (
        f"workbench_barcode_input_{token}_1"
    )


def _submit_or_focus_next_barcode(
    *,
    token: int,
    capacity: int,
    current_index: int,
    component_code: str,
    process_code: str,
    traycode: str,
    operator: str,
) -> None:
    """执行 submit_or_focus_next_barcode。"""
    slots = _barcode_keys(token, capacity)
    enabled_slots = [
        (index, text_key)
        for index, text_key, enabled_key in slots
        if st.session_state.get(enabled_key, True)
    ]
    completed = [
        (index, text_key)
        for index, text_key in enabled_slots
        if str(st.session_state.get(text_key) or "").strip()
    ]
    if enabled_slots and len(completed) == len(enabled_slots):
        barcodes = [
            str(st.session_state.get(text_key) or "").strip()
            for _, text_key in enabled_slots
        ]
        if not all(barcodes):
            missing_indexes = [
                str(index)
                for (index, text_key), barcode in zip(enabled_slots, barcodes)
                if not barcode
            ]
            st.session_state[INBOUND_ERROR_KEY] = (
                f"还有未填写的工件条码槽位：{'、'.join(missing_indexes)}"
            )
            return
        if len({barcode.casefold() for barcode in barcodes}) != len(barcodes):
            st.session_state[INBOUND_ERROR_KEY] = "启用的工件条码不能重复"
            return
        step_no = str(st.session_state.get(INBOUND_STEP_NO_KEY) or "")
        if not step_no:
            st.session_state[INBOUND_ERROR_KEY] = "请选择工序"
            return
        try:
            result = client.manual_inbound(
                product=component_code,
                process_code=process_code,
                step_no=step_no,
                traycode=traycode,
                barcodes=barcodes,
                tray_slots=[str(index) for index, _ in enabled_slots],
                operator=operator,
            )
        except ServiceError as exc:
            st.session_state[INBOUND_ERROR_KEY] = f"入站失败：{exc}"
            return
        st.session_state[INBOUND_SUBMITTED_KEY] = True
        traycode_value = result.get("traycode") or MISSING_TRAYCODE
        target = f"载具 {traycode_value}"
        st.session_state[INBOUND_MESSAGE_KEY] = (
            f"{target} 的 {result['count']} 个工件已入站："
            f"{'、'.join(result['barcodes'])}"
        )
        st.session_state.pop(INBOUND_ERROR_KEY, None)
        if not traycode:
            next_token = int(st.session_state.get(INBOUND_TOKEN_KEY, 0)) + 1
            st.session_state[INBOUND_TOKEN_KEY] = next_token
            st.session_state[INBOUND_SUBMITTED_KEY] = False
            st.session_state[INBOUND_FOCUS_KEY] = f"workbench_barcode_input_{next_token}_1"
        else:
            st.session_state[TRAY_INPUT_KEY] = ""
            st.session_state[INBOUND_FOCUS_KEY] = TRAY_INPUT_KEY
        return

    enabled_indexes = [index for index, _ in enabled_slots]
    if not enabled_indexes:
        st.session_state[INBOUND_FOCUS_KEY] = TRAY_INPUT_KEY
        return
    next_index = next(
        (index for index in enabled_indexes if index > current_index),
        enabled_indexes[0],
    )
    st.session_state[INBOUND_FOCUS_KEY] = (
        f"workbench_barcode_input_{token}_{next_index}"
    )


def _handle_barcode_change(
    *,
    widget_key: str,
    value_key: str,
    token: int,
    capacity: int,
    index: int,
    component_code: str,
    process_code: str,
    operator: str,
) -> None:
    """执行 handle_barcode_change。"""
    if st.session_state.get(INBOUND_SUBMITTED_KEY):
        return
    st.session_state[value_key] = str(
        st.session_state.get(widget_key) or ""
    ).strip()
    _submit_or_focus_next_barcode(
        token=token,
        capacity=capacity,
        current_index=index,
        component_code=component_code,
        process_code=process_code,
        traycode=str(st.session_state.get(INBOUND_TRAY_KEY) or ""),
        operator=operator,
    )


def _handle_enabled_change(
    *,
    token: int,
    capacity: int,
    index: int,
    component_code: str,
    process_code: str,
    operator: str,
) -> None:
    """执行 handle_enabled_change。"""
    if st.session_state.get(INBOUND_SUBMITTED_KEY):
        return
    _submit_or_focus_next_barcode(
        token=token,
        capacity=capacity,
        current_index=index,
        component_code=component_code,
        process_code=process_code,
        traycode=str(st.session_state.get(INBOUND_TRAY_KEY) or ""),
        operator=operator,
    )


def _handle_unlock_scan(
    scan_key: str,
    step_labels: dict[str, str],
    operator: str,
) -> None:
    """执行 handle_unlock_scan。"""
    barcode = str(st.session_state.get(scan_key) or "").strip()
    st.session_state[scan_key] = ""
    if not barcode:
        return
    st.session_state.pop(UNLOCK_ERROR_KEY, None)
    if not operator:
        st.session_state[UNLOCK_ERROR_KEY] = "侧边栏操作员不能为空"
        return

    locked, _ = client.list_locked_workpieces()
    workpiece_locked = any(
        str(item.get("workpiece")) == barcode for item in (locked or [])
    )
    if not workpiece_locked:
        try:
            flow_rows = client.product_flow_overview(barcode=barcode)
        except ServiceError as exc:
            st.session_state[UNLOCK_ERROR_KEY] = f"检查工件锁定状态失败：{exc}"
            return
        flow_locked = any(
            str(row.get("barcode")) == barcode
            and row.get("board_status") == "lock"
            for row in flow_rows
        )
        if not flow_locked:
            st.session_state[UNLOCK_ERROR_KEY] = f"工件条码 {barcode} 当前未锁定"
            return

    step_label = str(
        st.session_state.get("workbench_unlock_next_step") or "保持当前工序"
    )
    try:
        client.unlock_workpiece(
            workpiece=barcode,
            operator=operator,
            reason="工位操作台扫码解锁",
            confirmed=True,
            target_step=step_labels.get(step_label),
        )
    except ServiceError as exc:
        st.session_state[UNLOCK_ERROR_KEY] = f"工件解锁失败：{exc}"
        return
    common.flash("success", f"工件 {barcode} 已解锁；可重新判定放行。")
    st.session_state[UNLOCK_TOKEN_KEY] = (
        int(st.session_state.get(UNLOCK_TOKEN_KEY, 0)) + 1
    )
