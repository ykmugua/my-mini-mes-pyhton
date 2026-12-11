"""在制产品入站页。"""

from __future__ import annotations

import streamlit as st
from .. import client, common
from ..client import ApiError as ServiceError
from .state import BARCODE_COLUMNS_KEY, INBOUND_CAPACITY_KEY, INBOUND_ERROR_KEY, INBOUND_FOCUS_KEY, INBOUND_MESSAGE_KEY, INBOUND_PROCESS_KEY, INBOUND_STEP_KEY, INBOUND_STEP_NO_KEY, INBOUND_SUBMITTED_KEY, INBOUND_TOKEN_KEY, INBOUND_TRAY_KEY, TRAY_INPUT_KEY, _barcode_keys, _barcode_widget_key, _clear_inbound_inputs, _focus_scan_input, _preview_capacity, _reset_inbound_for_process_change, _reset_inbound_for_product_change, _reset_inbound_for_step_change
from .handlers import _handle_barcode_change, _handle_enabled_change, _handle_tray_change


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
