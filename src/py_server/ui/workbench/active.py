"""在制产品与当前载具绑定页。"""

from __future__ import annotations

import pandas as pd
import streamlit as st
from .. import display, client, common
from . import tray_list
from ..client import ApiError as ServiceError
from ..constants import ACTIVE_AND_TRAY_SECTION, VIEW_BY_TRAY, VIEW_BY_WORKPIECE, WORKPIECE_DOWNLINE_BUTTON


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
            tray_list.render_rows(rows=filtered, read_only=read_only)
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
