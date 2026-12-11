"""测试数据看板页面入口。"""

from __future__ import annotations

import streamlit as st
from ..constants import PAGE_TITLE_DASHBOARD
from .constants import DASHBOARD_VIEW_TABS
from .styles import COMPACT_CSS, _render_fullscreen_overlay
from .data import _load_config_devices
from .device import _render_cards_fragment, _render_device_manager, _render_display_order
from .statistics import _render_step_fragment
from .statistics_workspace import render_statistics


def render() -> None:
    """执行 render。"""
    st.markdown(COMPACT_CSS, unsafe_allow_html=True)
    st.title(PAGE_TITLE_DASHBOARD)

    # 监控设备管理保持在页面顶部，不在 fragment 内，避免刷新打断
    devices = _load_config_devices()
    _render_device_manager(devices)

    # 监控内容用 tab 组织：设备页 / 工序页 / 统计页
    with st.container(border=True, key="dashboard_device_page"):
        tab_device, tab_step, tab_statistics = st.tabs(
            ["设备页", "工序页", "统计页"],
            key=DASHBOARD_VIEW_TABS,
        )
        # 全屏按钮属于 tag_page 容器，切换页签时保持挂载。
        _render_fullscreen_overlay()
        # 页签切换由前端完成，避免整页 rerun 期间主滚动容器暂时失去滚动高度。
        with tab_device:
            _render_display_order(devices)
            _render_cards_fragment()
        with tab_step:
            _render_step_fragment()
        with tab_statistics:
            render_statistics()
