"""页面：工位操作台（工件入站、在制产品、载具解绑、工件解锁）。"""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from . import display

from . import client, common, workbench_tray_list
from .client import ApiError as ServiceError
from ..constants import MISSING_TRAYCODE, is_missing_traycode
from .constants import (
    ACTIVE_AND_TRAY_SECTION,
    LOCKED_WORKPIECES_SECTION,
    PAGE_TITLE_WORKBENCH,
    VIEW_BY_TRAY,
    VIEW_BY_WORKPIECE,
    WORKPIECE_DOWNLINE_BUTTON,
)

INBOUND_TRAY_KEY = "workbench_inbound_active_tray"
INBOUND_CAPACITY_KEY = "workbench_inbound_capacity"
INBOUND_ERROR_KEY = "workbench_inbound_error"
INBOUND_TOKEN_KEY = "workbench_inbound_token"
INBOUND_SUBMITTED_KEY = "workbench_inbound_submitted"
INBOUND_MESSAGE_KEY = "workbench_inbound_message"
INBOUND_FOCUS_KEY = "workbench_inbound_focus_key"
INBOUND_STEP_KEY = "workbench_process_step"
INBOUND_STEP_NO_KEY = "workbench_inbound_step_no"
INBOUND_PROCESS_KEY = "workbench_inbound_process"
TRAY_INPUT_KEY = "workbench_inbound_tray_input"
BARCODE_COLUMNS_KEY = "workbench_barcode_columns"
UNLOCK_ERROR_KEY = "workbench_unlock_error"
UNLOCK_TOKEN_KEY = "workbench_unlock_token"
UNBIND_SCAN_KEY = "workbench_unbind_scan"
UNBIND_TOKEN_KEY = "workbench_unbind_token"
UNBIND_PENDING_KEY = "workbench_unbind_pending"
WIP_DOWNLINE_CLICK_KEY = "wip_downline_click"
WIP_DOWNLINE_BARCODES_KEY = "wip_downline_barcodes"
WIP_DOWNLINE_PENDING_KEY = "wip_downline_pending_barcode"


def _text(value: Any) -> str:
    """执行 text。"""
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text.lower() in {"nan", "none"} else text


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


def _focus_scan_input(
    scan_key: str,
    marker: str,
    *,
    select_existing: bool = False,
) -> None:
    """Focus a scanner field once after an explicit scan-flow transition."""
    st.html(
        f"""
        <div data-scan-focus-marker="{marker}"></div>
        <script>
        (() => {{
          const marker = "{marker}";
          let attempts = 0;
          const timer = setInterval(() => {{
            attempts += 1;
            const root = document.querySelector('.st-key-{scan_key}');
            const input = root?.querySelector('input');
            if (input && !input.disabled) {{
              input.focus({{ preventScroll: true }});
              if ({str(select_existing).lower()}) input.select();
              clearInterval(timer);
              return;
            }}
            if (attempts >= 30) clearInterval(timer);
          }}, 100);
        }})();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


def _reset_inbound_batch() -> None:
    """执行 reset_inbound_batch。"""
    st.session_state[TRAY_INPUT_KEY] = ""
    st.session_state.pop(INBOUND_TRAY_KEY, None)
    st.session_state.pop(INBOUND_CAPACITY_KEY, None)
    st.session_state.pop(INBOUND_ERROR_KEY, None)
    st.session_state.pop(INBOUND_MESSAGE_KEY, None)
    st.session_state[INBOUND_SUBMITTED_KEY] = False
    st.session_state[INBOUND_TOKEN_KEY] = (
        int(st.session_state.get(INBOUND_TOKEN_KEY, 0)) + 1
    )


def _reset_inbound_for_product_change() -> None:
    """执行 reset_inbound_for_product_change。"""
    st.session_state.pop(INBOUND_PROCESS_KEY, None)
    st.session_state.pop(INBOUND_STEP_KEY, None)
    st.session_state.pop(INBOUND_STEP_NO_KEY, None)
    _reset_inbound_batch()


def _reset_inbound_for_process_change() -> None:
    """切换工艺时清空工序和扫码批次。"""
    st.session_state.pop(INBOUND_STEP_KEY, None)
    st.session_state.pop(INBOUND_STEP_NO_KEY, None)
    _reset_inbound_batch()


def _reset_inbound_for_step_change() -> None:
    """执行 reset_inbound_for_step_change。"""
    _reset_inbound_batch()


def _barcode_keys(token: int, capacity: int) -> list[tuple[int, str, str]]:
    """执行 barcode_keys。"""
    return [
        (
            index,
            f"workbench_barcode_{token}_{index}",
            f"workbench_barcode_enabled_{token}_{index}",
        )
        for index in range(1, capacity + 1)
    ]


def _barcode_widget_key(
    token: int,
    index: int,
    *,
    enabled: bool,
    submitted: bool,
) -> str:
    """执行 barcode_widget_key。"""
    if submitted:
        return f"workbench_barcode_locked_{token}_{index}"
    prefix = "workbench_barcode_input" if enabled else "workbench_barcode_disabled"
    return f"{prefix}_{token}_{index}"


def _preview_capacity(trays: list[dict], allowed_models: list[str]) -> int:
    """执行 preview_capacity。"""
    allowed = {model.casefold() for model in allowed_models}
    capacities = [
        int(tray.get("capacity") or 0)
        for tray in trays
        if bool(tray.get("enabled"))
        and _text(tray.get("tray_model")).casefold() in allowed
        and int(tray.get("capacity") or 0) > 0
    ]
    return max(capacities, default=0)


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


def _clear_inbound_inputs() -> None:
    """执行 clear_inbound_inputs。"""
    st.session_state[TRAY_INPUT_KEY] = ""
    st.session_state[INBOUND_SUBMITTED_KEY] = False
    st.session_state.pop(INBOUND_TRAY_KEY, None)
    st.session_state.pop(INBOUND_CAPACITY_KEY, None)
    st.session_state.pop(INBOUND_ERROR_KEY, None)
    st.session_state.pop(INBOUND_MESSAGE_KEY, None)
    st.session_state[INBOUND_TOKEN_KEY] = (
        int(st.session_state.get(INBOUND_TOKEN_KEY, 0)) + 1
    )
    st.session_state[INBOUND_FOCUS_KEY] = TRAY_INPUT_KEY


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


def _render_inbound(
    *,
    product_options: list[str],
    trays: list[dict],
    read_only: bool,
) -> None:
    """执行 render_inbound。"""
    if not product_options:
        st.warning("没有已启用且绑定工艺的产品型号，请先维护组件与工艺配置。")
        return

    st.session_state.setdefault(TRAY_INPUT_KEY, "")
    st.session_state.setdefault(INBOUND_SUBMITTED_KEY, False)
    st.session_state.setdefault(BARCODE_COLUMNS_KEY, 2)
    model_column, process_column, step_column, columns_column = st.columns(
        [3, 2, 2, 1],
        vertical_alignment="bottom",
    )
    with model_column:
        component_code = st.selectbox(
            "产品型号",
            product_options,
            index=None,
            placeholder="请选择产品型号",
            key="workbench_component_code",
            persist_state="session",
            on_change=_reset_inbound_for_product_change,
        )
    process_options: list[str] = []
    if component_code:
        try:
            process_options = [
                f"{item['process_code']} · {item.get('process_name') or '未命名工艺'}"
                for item in client.workbench_processes(component_code)
            ]
        except ServiceError as exc:
            st.error(f"读取产品工艺列表失败：{exc}")
    with process_column:
        process_label = st.selectbox(
            "工艺",
            process_options,
            index=0 if len(process_options) == 1 else None,
            placeholder="请先选择产品型号" if not component_code else "请选择工艺",
            key=INBOUND_PROCESS_KEY,
            persist_state="session",
            on_change=_reset_inbound_for_process_change,
            disabled=not component_code or not process_options,
        )
    recipe = None
    route_options: dict[str, dict] = {}
    selected_process_code = str(process_label).split(" · ", 1)[0] if process_label else ""
    if component_code and selected_process_code:
        try:
            recipe = client.workbench_recipe(component_code, selected_process_code)
        except ServiceError as exc:
            st.error(f"读取产品工艺失败：{exc}")
        if recipe is not None:
            route_options = {
                f"{route['step_no']} · {route.get('step_name') or '未命名工序'}": route
                for route in recipe["steps"]
            }
    with step_column:
        step_label = st.selectbox(
            "工序",
            list(route_options),
            index=None,
            placeholder="请选择工序" if selected_process_code else "请先选择产品型号和工艺",
            key=INBOUND_STEP_KEY,
            persist_state="session",
            on_change=_reset_inbound_for_step_change,
            disabled=not selected_process_code or not route_options,
        )
        if selected_process_code and recipe is not None and not route_options:
            st.warning("当前工艺没有配置工序")
    with columns_column:
        columns_per_row = int(st.number_input(
            "每行工件条码输入框数量",
            min_value=1,
            max_value=4,
            step=1,
            key=BARCODE_COLUMNS_KEY,
            persist_state="session",
        ))
    if not component_code or not selected_process_code or recipe is None:
        return
    if not route_options:
        return
    if not step_label:
        st.session_state.pop(INBOUND_STEP_NO_KEY, None)
        return
    route = route_options[step_label]
    st.session_state[INBOUND_STEP_NO_KEY] = str(route["step_no"])
    allowed_models = list(route["tray_models"])

    error = st.session_state.pop(INBOUND_ERROR_KEY, "")
    if error:
        st.error(error)
    active_traycode = str(st.session_state.get(INBOUND_TRAY_KEY) or "")
    if not allowed_models:
        capacity = 1
    else:
        capacity = (
            int(st.session_state.get(INBOUND_CAPACITY_KEY) or 0)
            if active_traycode
            else _preview_capacity(trays, allowed_models)
        )
    token = int(st.session_state.get(INBOUND_TOKEN_KEY, 0))
    operator = common.operator()

    if allowed_models:
        st.text_input(
            "扫描载具号",
            key=TRAY_INPUT_KEY,
            placeholder="扫描新载具后回车",
            on_change=_handle_tray_change,
            args=(TRAY_INPUT_KEY, trays, allowed_models),
            disabled=read_only,
            persist_state="session",
        )
    else:
        st.caption("该工序未配置载具型号：按无载具工件逐个入站。")

    if capacity:
        enabled_count = 0
        completed_count = 0
        barcode_slots = _barcode_keys(token, capacity)
        submitted = bool(st.session_state.get(INBOUND_SUBMITTED_KEY))
        for row_start in range(0, len(barcode_slots), columns_per_row):
            row_slots = barcode_slots[row_start:row_start + columns_per_row]
            columns = st.columns(columns_per_row)
            for column, (index, value_key, enabled_key) in zip(columns, row_slots):
                with column:
                    with st.container(border=True):
                        st.session_state.setdefault(value_key, "")
                        st.session_state.setdefault(enabled_key, True)
                        enabled = bool(st.session_state.get(enabled_key, True))
                        widget_key = _barcode_widget_key(
                            token,
                            index,
                            enabled=enabled,
                            submitted=submitted,
                        )
                        checkbox_key = (
                            f"workbench_barcode_enabled_locked_{token}_{index}"
                            if submitted
                            else enabled_key
                        )
                        if widget_key not in st.session_state:
                            st.session_state[widget_key] = st.session_state.get(
                                value_key, ""
                            )
                        if submitted and checkbox_key not in st.session_state:
                            st.session_state[checkbox_key] = enabled
                        input_column, enabled_column = st.columns(
                            [4, 1],
                            vertical_alignment="bottom",
                        )
                        with input_column:
                            st.text_input(
                                f"工件条码 {index}",
                                key=widget_key,
                                placeholder="扫描工件条码后回车",
                                on_change=_handle_barcode_change,
                                kwargs={
                                    "widget_key": widget_key,
                                    "value_key": value_key,
                                    "token": token,
                                    "capacity": capacity,
                                    "index": index,
                                    "component_code": component_code,
                                    "process_code": selected_process_code,
                                    "operator": operator,
                                },
                                disabled=(
                                    read_only
                                    or submitted
                                    or not enabled
                                    or (bool(allowed_models) and not active_traycode)
                                ),
                                persist_state="session",
                            )
                        with enabled_column:
                            st.checkbox(
                                "启用",
                                key=checkbox_key,
                                on_change=_handle_enabled_change,
                                kwargs={
                                    "token": token,
                                    "capacity": capacity,
                                    "index": index,
                                    "component_code": component_code,
                                    "process_code": selected_process_code,
                                    "operator": operator,
                                },
                                disabled=read_only or submitted,
                                persist_state="session",
                            )
                        if enabled:
                            enabled_count += 1
                            if str(st.session_state.get(value_key) or "").strip():
                                completed_count += 1

        progress = completed_count / enabled_count if enabled_count else 0.0
        st.progress(progress)
        st.caption(f"已输入 {completed_count}/{enabled_count}")
        st.button(
            "清空输入",
            type="tertiary",
            icon=":material/backspace:",
            key="workbench_inbound_clear",
            on_click=_clear_inbound_inputs,
            disabled=read_only,
        )

    message = st.session_state.get(INBOUND_MESSAGE_KEY)
    if message:
        st.success(message)

    focus_key = st.session_state.pop(INBOUND_FOCUS_KEY, None)
    if focus_key and not read_only:
        _focus_scan_input(
            focus_key,
            marker=f"{token}-{capacity}-{completed_count if capacity else 0}",
            select_existing=focus_key == TRAY_INPUT_KEY,
        )


def _render_tray_unbind(*, trays: list[dict], read_only: bool) -> None:
    """执行 render_tray_unbind。"""
    st.text_input(
        "扫描载具号",
        key=UNBIND_SCAN_KEY,
        placeholder="扫描已绑定载具号后回车",
        on_change=_handle_unbind_scan,
        disabled=read_only,
    )
    pending_traycode = str(st.session_state.get(UNBIND_PENDING_KEY) or "")
    if not pending_traycode:
        return
    if read_only:
        st.session_state[UNBIND_PENDING_KEY] = ""
        return
    _confirm_tray_unbind(pending_traycode)


@st.dialog(
    "确认载具解绑",
    icon=":material/link_off:",
    on_dismiss=_clear_unbind_pending,
)
def _confirm_tray_unbind(traycode: str) -> None:
    """确认后解除载具与全部工件的绑定。"""
    st.write(f"确定解绑载具 **{traycode}** 绑定的全部工件吗？")
    with st.container(horizontal=True, horizontal_alignment="left"):
        if st.button("取消", key="workbench_unbind_cancel"):
            st.session_state[UNBIND_PENDING_KEY] = ""
            st.rerun()
        if st.button("确认解绑", type="primary", key="workbench_unbind_confirm"):
            try:
                result = client.unbind_tray(
                    traycode=traycode,
                    operator=common.operator(),
                    confirmed=True,
                )
            except ServiceError as exc:
                st.error(f"载具解绑失败：{exc}")
                return
            st.session_state[UNBIND_PENDING_KEY] = ""
            common.flash(
                "success",
                f"载具 {result['traycode']} 已解绑 {result['count']} 个工件。",
            )
            st.rerun()


def _render_product_unlock(*, steps: list[dict], read_only: bool) -> None:
    """执行 render_product_unlock。"""
    step_labels = {
        f"{step['step_no']} · {step.get('step_name') or ''}": str(step["step_no"])
        for step in steps
        if bool(step.get("enabled", True))
    }
    error = st.session_state.pop(UNLOCK_ERROR_KEY, "")
    if error:
        st.error(error)
    token = int(st.session_state.get(UNLOCK_TOKEN_KEY, 0))
    scan_key = f"workbench_unlock_scan_{token}"
    barcode_col, step_col = st.columns([2, 1], vertical_alignment="bottom")
    with barcode_col:
        st.text_input(
            "扫描工件条码",
            key=scan_key,
            placeholder="扫描已锁定工件条码后回车",
            on_change=_handle_unlock_scan,
            args=(scan_key, step_labels, common.operator()),
            disabled=read_only,
        )
    with step_col:
        st.selectbox(
            "解锁后所在工序",
            ["保持当前工序", *step_labels],
            key="workbench_unlock_next_step",
            disabled=read_only,
        )
    if not read_only:
        _focus_scan_input(scan_key, f"unlock-{token}")
    st.caption("解锁原因自动记录为“工位操作台扫码解锁”，操作员取自左侧边栏。")
    _render_locked_workpieces()


def _render_locked_workpieces() -> None:
    """显示当前被锁定工件及其在制上下文。"""
    with st.container(border=True):
        st.subheader(LOCKED_WORKPIECES_SECTION)
        try:
            rows = client.list_locked_workpieces()[0] or []
        except ServiceError as exc:
            st.error(f"读取已锁定工件失败：{exc}")
            return
        if not rows:
            st.info("当前没有已锁定工件")
            return
        frame = pd.DataFrame([{
            "barcode": row.get("barcode") or "",
            "componentcode": row.get("componentcode") or "",
            "process_code": row.get("process_code") or "",
            "traycode": row.get("traycode") or "/",
            "tray_slot": row.get("tray_slot") or "/",
            "current_step": row.get("current_step") or "",
            "next_step": row.get("next_step") or "",
            "last_report_device": row.get("last_report_device") or "",
            "last_report_note": row.get("last_report_note") or "",
            "locked_at": row.get("locked_at") or "",
            "updated_at": row.get("updated_at") or "",
        } for row in rows])
        display.dataframe(
            frame,
            hide_index=True,
            width="stretch",
            alt="已锁定工件列表",
        )


def _active_product_frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame([{
        "barcode": row.get("barcode") or "",
        "componentcode": row.get("componentcode") or "",
        "process_code": row.get("process_code") or "",
        "traycode": row.get("traycode") or "/",
        "tray_slot": row.get("tray_slot") or "/",
        "board_status": row.get("board_status") or "",
        "current_step": row.get("current_step") or "",
        "next_step": row.get("next_step") or "",
        "last_report_device": row.get("last_report_device") or "",
        "last_report_note": row.get("last_report_note") or "",
        "updated_at": row.get("updated_at") or "",
    } for row in rows])


def _render_active_and_tray(*, read_only: bool) -> None:
    with st.container(border=True):
        st.subheader(ACTIVE_AND_TRAY_SECTION)
        try:
            rows = client.active_products()
        except ServiceError as exc:
            st.error(f"读取在制与载具失败：{exc}")
            return
        if not rows:
            st.info("当前没有在制工件")
            return

        product_options = ["全部"] + sorted({str(r.get("componentcode") or "") for r in rows if r.get("componentcode")})
        tray_options = ["全部"] + sorted({str(r.get("traycode") or "/") for r in rows if str(r.get("traycode") or "/") != "/"})
        c1, c2, c3 = st.columns([1, 1, 1])
        view = c1.segmented_control(
            "视图",
            [VIEW_BY_WORKPIECE, VIEW_BY_TRAY],
            key="active_tray_view",
        )
        product_filter = c2.selectbox("产品", product_options, key="active_product_filter")
        tray_filter = c3.selectbox("载具", tray_options, key="active_tray_filter")

        filtered = list(rows)
        if product_filter != "全部":
            filtered = [r for r in filtered if str(r.get("componentcode") or "") == product_filter]
        if tray_filter != "全部":
            filtered = [r for r in filtered if str(r.get("traycode") or "/") == tray_filter]
        if not filtered:
            st.info("当前筛选条件下没有在制工件")
            return

        if view == VIEW_BY_TRAY:
            workbench_tray_list.render_rows(rows=filtered, read_only=read_only)
            return

        frame = _active_product_frame(filtered)
        display.dataframe(
            frame,
            hide_index=True,
            width="stretch",
            alt="当前在制产品列表",
            on_select="rerun",
            selection_mode="single-row",
            key="active_products_table",
        )
        event = st.session_state.get("active_products_table")
        selected_rows = []
        if hasattr(event, "selection"):
            selected_rows = getattr(event.selection, "rows", []) or []
        selected = None
        if selected_rows and isinstance(selected_rows[0], int) and 0 <= selected_rows[0] < len(filtered):
            selected = filtered[selected_rows[0]]

        if st.button(
            WORKPIECE_DOWNLINE_BUTTON,
            disabled=read_only or selected is None,
            key="active_downline_product",
            help="将选中的工件下线，并保留测试数据和流转历史" if selected is not None else None,
        ):
            if selected:
                try:
                    result = client.workpiece_downline(
                        barcode=str(selected.get("barcode") or ""),
                        operator=common.operator(),
                        confirmed=True,
                    )
                    st.toast(f"工件 {result['barcode']} 已下线")
                    st.rerun()
                except ServiceError as exc:
                    st.error(f"工件下线失败：{exc}")

def render() -> None:
    """执行 render。"""
    common.init_session()
    st.title(PAGE_TITLE_WORKBENCH)
    st.caption("现场工位的一站式操作：工件入站、在制与载具、工件解锁。")
    common.render_flash()
    common.render_readonly_notice()
    read_only = not common.can_edit()

    snapshot, error = client.master_snapshot()
    common.show_error(error)
    if not snapshot:
        st.error("无法读取主数据，工位操作台暂不可用。")
        return
    products = snapshot.get("components", [])
    processes = snapshot.get("processes", [])
    steps = snapshot.get("steps", [])
    trays = snapshot.get("trays", [])
    product_options = _eligible_products(products, processes)

    inbound_tab, status_tray_tab, unlock_tab = st.tabs(
        ["工件入站", ACTIVE_AND_TRAY_SECTION, "工件解锁"],
        key="workbench_tabs",
        on_change="rerun",
    )
    if inbound_tab.open:
        with inbound_tab:
            _render_inbound(
                product_options=product_options,
                trays=trays,
                read_only=read_only,
            )
    if status_tray_tab.open:
        with status_tray_tab:
            _render_active_and_tray(read_only=read_only)
    if unlock_tab.open:
        with unlock_tab:
            _render_product_unlock(steps=steps, read_only=read_only)
