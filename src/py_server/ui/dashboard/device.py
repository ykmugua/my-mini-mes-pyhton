"""设备页、监控设备管理和卡片 fragment。"""

from __future__ import annotations

import pandas as pd
import streamlit as st
from .. import display, client
from ..constants import ADD_MONITOR_DEVICE_BUTTON, MONITOR_DEVICE_SECTION, SELECT_DEVICE_LABEL, SELECT_PROCESS_LABEL, SELECT_PROCESS_PLACEHOLDER, SAVE_MONITOR_DEVICES_BUTTON, STEP_FILTER_LABEL
from streamlit_sortables import sort_items
from .constants import DASHBOARD_CARD_DEFAULT_VIEW, DASHBOARD_CARD_HEIGHT, DASHBOARD_CARD_VIEWS, DEFAULT_COLS, MON_DEL_CLICK, MON_DEL_PENDING, status_refresh_interval, step_refresh_interval
from .data import _device_stats, _effective_stat_range, _load_config_devices, _process_device_step_map, _process_options, _process_step_map, _read_display_status, _read_station_barcode_cards, _read_summary, _registered_devices, _save_config_devices, _set_device_enabled, _step_names
from .components import _barcode_columns_for_flow_columns, _card_stats_signature, _chart, _product_card_html


def _rerun_dashboard_app() -> None:
    """切换卡片视图时整页重绘，清理已移除控件的残留节点。"""
    st.rerun(scope="app")


def _request_mon_delete() -> None:
    """执行 request_mon_delete。"""
    click = st.session_state.get(MON_DEL_CLICK)
    if click is None:
        return
    row = int(click["row"])
    ids = st.session_state.get("_mon_config_ids", [])
    if 0 <= row < len(ids):
        st.session_state[MON_DEL_PENDING] = ids[row]


def _clear_mon_delete() -> None:
    """执行 clear_mon_delete。"""
    st.session_state.pop(MON_DEL_PENDING, None)


@st.dialog(
    "确认移除监控设备", icon=":material/delete_forever:", on_dismiss=_clear_mon_delete
)
def _confirm_mon_delete(dev: dict) -> None:
    """执行 confirm_mon_delete。"""
    st.write(f"确定从监控中移除 **{dev['name']} ({dev['device_id']})** 吗？")
    st.caption("仅从监控列表移除，不会删除设备注册页中的设备。")
    with st.container(horizontal=True, horizontal_alignment="left"):
        if st.button("取消", key="cancel_mon_del"):
            _clear_mon_delete()
            st.rerun()
        if st.button("确认移除", type="primary", key="confirm_mon_del"):
            current = client.dashboard_devices()
            new_list = [d for d in current if d["device_id"] != dev["device_id"]]
            _save_config_devices(new_list)
            _clear_mon_delete()
            st.toast("已移除")
            st.rerun()


@st.fragment(run_every=status_refresh_interval)
def _render_card_status_fragment(
    device_id: str,
    name: str,
    barcode: str,
    barcode_cards: list[dict] | None = None,
    barcode_columns: int = 1,
) -> None:
    """只刷新设备状态、计时和载具内条码卡片。"""
    status_info = _read_display_status(device_id)
    display_status = str(status_info.get("status") or "离线")
    elapsed = status_info.get("elapsed")
    show_time = elapsed is not None and bool(status_info.get("show_timer"))
    current_cards = _read_station_barcode_cards(device_id, barcode)
    st.html(
        _product_card_html(
            name,
            current_cards or barcode_cards,
            barcode,
            display_status,
            int(elapsed) if show_time else 0,
            show_time,
            barcode_columns,
        )
    )


@st.fragment(run_every=step_refresh_interval)
def _render_chart_watch_fragment(
    device_id: str, applied_range, barcode_cards: list[dict] | None = None
) -> None:
    """只检测统计/状态签名；变化时触发一次完整重绘，不每秒重建卡片。"""
    chart_key = f"chart_sig_{device_id}"
    status_info = _read_display_status(device_id)
    stats = _device_stats(device_id, applied_range)
    signature = _card_stats_signature(stats, status_info, barcode_cards)
    if st.session_state.get(chart_key) != signature:
        st.session_state[chart_key] = signature
        st.rerun()


@st.fragment
def _render_one_card_fragment(device: dict) -> None:
    """每张卡片独立 fragment：toggle 只重绘当前卡片，不影响其他卡片。"""
    data = _read_summary(device["device_id"]) or {}
    applied = _effective_stat_range()
    data = {**data, **_device_stats(device["device_id"], applied)}
    fallback_barcode = str(data.get("barcode") or "")
    data["barcode_cards"] = _read_station_barcode_cards(
        device["device_id"], fallback_barcode
    )
    _render_card(device, data)
    _render_chart_watch_fragment(device["device_id"], applied, data["barcode_cards"])


def _render_card(device: dict, data: dict | None) -> str:
    """渲染卡片内容，并在底部提供独立视图切换。"""
    data = data or {}
    name = device.get("name") or device.get("device_id")
    device_id = device.get("device_id", "")
    view_key = f"dashboard_card_view_{device_id}"
    barcode_cards = list(data.get("barcode_cards") or [])
    flow_columns = int(st.session_state.get("mon_cols", DEFAULT_COLS))
    barcode_columns = _barcode_columns_for_flow_columns(flow_columns)
    # 四种视图保持同一固定高度，内容超出时在卡片内部滚动。
    with st.container(
        border=True,
        height=DASHBOARD_CARD_HEIGHT,
        key=f"dashboard_flow_card_{device_id}",
    ):
        st.markdown(f"##### {name}", text_alignment="center")
        selected_view = st.segmented_control(
            "卡片视图",
            options=list(DASHBOARD_CARD_VIEWS),
            default=DASHBOARD_CARD_DEFAULT_VIEW,
            key=view_key,
            label_visibility="collapsed",
            width="content",
            wrap=False,
            on_change=_rerun_dashboard_app,
        )
        selected_view = str(selected_view or DASHBOARD_CARD_DEFAULT_VIEW)
        status_info = _read_display_status(device_id)
        display_status = str(status_info.get("status") or "离线")
        barcode = (
            "None"
            if display_status in {"空闲", "离线", "禁用"} or not data.get("barcode")
            else str(data["barcode"])
        )
        content = st.empty()
        with content.container():
            if selected_view == "监控":
                _render_card_status_fragment(
                    device_id,
                    name,
                    barcode,
                    barcode_cards,
                    barcode_columns,
                )
            elif selected_view == "统计":
                chart_key = f"chart_sig_{device_id}"
                signature = _card_stats_signature(data, status_info, barcode_cards)
                if st.session_state.get(chart_key) != signature:
                    st.session_state[chart_key] = signature
                # 即使签名未变化也必须渲染，否则无数据/重绘后图表和文字会消失。
                st.plotly_chart(
                    _chart(data),
                    width="stretch",
                    config={"displayModeBar": False},
                    alt=f"{name} 测试数据统计条形图",
                    key=f"chart_{device_id}",
                )
            elif selected_view == "失败详情":
                details = client.station_fail_details(device_id)
                if details:
                    frame = pd.DataFrame(
                        [
                            {"工件条码": d["barcode"], "失败信息": d["test_item"]}
                            for d in details
                        ]
                    )
                    display.dataframe(
                        frame,
                        hide_index=True,
                        width="stretch",
                        alt=f"{name} 失败项明细列表",
                    )
                else:
                    st.caption("暂无失败记录")
            elif selected_view == "设备控制":
                enabled = bool(device.get("enable", True))
                toggle_key = f"device_enabled_{device_id}"
                if toggle_key not in st.session_state:
                    st.session_state[toggle_key] = enabled
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown("设备开启")
                    st.toggle(
                        "设备开启",
                        key=toggle_key,
                        label_visibility="collapsed",
                        on_change=_set_device_enabled,
                        args=(device_id,),
                    )
    return selected_view


def _render_device_manager(config_devices: list[dict]) -> list[dict]:
    """监控设备管理（新增/编辑/删除），默认折叠容器。"""
    all_config = list(config_devices)

    with st.expander("监控设备管理", expanded=False):
        step_names = _step_names()

        st.subheader(MONITOR_DEVICE_SECTION)

        # 新增：按工艺配置决定设备归属工序
        registered = _registered_devices()
        shown_ids = [x["device_id"] for x in all_config]
        candidates = [d for d in registered if d["device_id"] not in shown_ids]

        if candidates:
            process_options = _process_options()
            selected_process_label = st.selectbox(
                SELECT_PROCESS_LABEL,
                list(process_options),
                index=None,
                placeholder=SELECT_PROCESS_PLACEHOLDER,
                key="mon_process_select",
                persist_state="session",
                on_change="rerun",
            )
            selected_process_code = process_options.get(selected_process_label or "")
            process_device_steps = (
                _process_device_step_map(selected_process_code)
                if selected_process_code
                else {}
            )
            process_steps = (
                _process_step_map(selected_process_code)
                if selected_process_code
                else []
            )
            step_filter_options = ["全部"] + [
                f"{step_no} - {step_name}" for step_no, step_name in process_steps
            ]
            selected_step_filter = st.selectbox(
                STEP_FILTER_LABEL,
                step_filter_options,
                key="mon_filter_step",
                persist_state="session",
                on_change="rerun",
                disabled=not selected_process_code,
            )
            filtered_device_ids = {
                device_id
                for device_id, (step_no, _) in process_device_steps.items()
                if selected_step_filter == "全部"
                or selected_step_filter.startswith(f"{step_no} - ")
            }
            filtered = [d for d in candidates if d["device_id"] in filtered_device_ids]
            if filtered:
                with st.form("mon_device_create_form", clear_on_submit=False):
                    picked = st.selectbox(
                        SELECT_DEVICE_LABEL,
                        options=[d["device_id"] for d in filtered],
                        key="mon_add_select",
                    )
                    submitted = st.form_submit_button(ADD_MONITOR_DEVICE_BUTTON)
                if submitted:
                    d = next(x for x in filtered if x["device_id"] == picked)
                    step_no, step_name = process_device_steps[d["device_id"]]
                    all_config.append(
                        {
                            "device_id": d["device_id"],
                            "name": d.get("device_name") or d["device_id"],
                            "step_no": step_no,
                            "step_name": step_name,
                            "enable": True,
                        }
                    )
                    _save_config_devices(all_config)
                    st.toast(f"已添加 {d['device_id']}")
                    st.rerun()
            else:
                st.info("当前筛选条件下没有可添加的设备。")
        else:
            st.info("设备注册页中没有可添加的启用设备。")

        # 列表（data_editor + 删除列）
        st.session_state["_mon_config_ids"] = [d["device_id"] for d in all_config]
        frame = pd.DataFrame(
            [
                {
                    "设备编号": d["device_id"],
                    "设备名称": d["name"],
                    "所属工序": (
                        d.get("step_name")
                        or (f"工序{d['step_no']}" if d.get("step_no") else "")
                    ),
                    "删除": "删除",
                }
                for d in all_config
            ]
        )
        edited = None
        if all_config:
            edited = display.data_editor(
                frame,
                column_config={
                    "设备编号": st.column_config.TextColumn(
                        "设备编号", disabled=True, width="medium"
                    ),
                    "设备名称": st.column_config.TextColumn(
                        "设备名称", required=True, width="medium"
                    ),
                    "所属工序": st.column_config.TextColumn(
                        "所属工序", disabled=True, width="medium"
                    ),
                    "删除": st.column_config.ButtonColumn(
                        "删除",
                        type="tertiary",
                        on_click=_request_mon_delete,
                        key=MON_DEL_CLICK,
                        width="small",
                    ),
                },
                hide_index=True,
                num_rows="fixed",
                width="stretch",
                alt="监控设备列表",
            )
        else:
            st.info("暂无监控设备，请在上方新增")

        if st.button(
            SAVE_MONITOR_DEVICES_BUTTON, icon=":material/save:", key="mon_save_names"
        ):
            if edited is not None:
                name_map = dict(zip(edited["设备编号"], edited["设备名称"]))
                new_list = []
                for d in all_config:
                    nd = dict(d)
                    if nd["device_id"] in name_map:
                        nd["name"] = name_map[nd["device_id"]]
                    new_list.append(nd)
                _save_config_devices(new_list)
                st.toast("监控设备已保存")
                st.rerun()

        pending = st.session_state.get(MON_DEL_PENDING)
        if pending:
            dev = next((d for d in all_config if d["device_id"] == pending), None)
            if dev is None:
                _clear_mon_delete()
            else:
                _confirm_mon_delete(dev)

    return all_config


def _render_display_order(all_config: list[dict]) -> None:
    """显示设置：拖拽顺序和每行卡片数。"""
    with st.container(
        horizontal=True,
        vertical_alignment="top",
        wrap=False,
        gap="xsmall",
    ):
        with st.container(width="stretch", gap="xxsmall"):
            st.caption("调整顺序")
            if all_config:
                labels = [f"{d['name']} ({d['device_id']})" for d in all_config]
                sorted_labels = sort_items(
                    labels,
                    direction="horizontal",
                    key="dashboard_device_order_sort",
                )
                label_to_dev = {f"{d['name']} ({d['device_id']})": d for d in all_config}
                new_list = [label_to_dev[x] for x in sorted_labels if x in label_to_dev]
                if (
                    new_list
                    and len(new_list) == len(all_config)
                    and new_list != all_config
                ):
                    _save_config_devices(new_list)
            else:
                st.info("当前没有显示的设备，请先在“监控设备列表”中新增")
        with st.container(width=176, gap="xxsmall"):
            st.caption("每行卡片数")
            st.number_input(
                "每行卡片数",
                min_value=1,
                max_value=12,
                value=DEFAULT_COLS,
                step=1,
                key="mon_cols",
                label_visibility="collapsed",
                width="stretch",
            )


def _render_cards_fragment() -> None:
    """只负责静态卡片布局；状态条和图表变化由独立 fragment 局部刷新。"""
    devices = _load_config_devices()
    n_cols = max(1, int(st.session_state.get("mon_cols", DEFAULT_COLS)))
    if not devices:
        st.info("当前没有显示的设备，请在“监控设备列表”中新增")
        return
    rows = [devices[i : i + n_cols] for i in range(0, len(devices), n_cols)]
    for row in rows:
        row_cols = st.columns(n_cols, gap="small")
        for idx, col in enumerate(row_cols):
            if idx < len(row):
                with col:
                    _render_one_card_fragment(row[idx])
