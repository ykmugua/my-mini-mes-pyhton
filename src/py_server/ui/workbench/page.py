"""工位操作台页面入口。"""

from __future__ import annotations

import streamlit as st
from .. import client, common
from ..constants import ACTIVE_AND_TRAY_SECTION, PAGE_TITLE_WORKBENCH
from .handlers import _eligible_products
from .inbound import _render_inbound
from .controls import _render_product_unlock
from .active import _render_active_and_tray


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
