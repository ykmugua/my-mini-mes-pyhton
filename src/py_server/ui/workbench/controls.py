"""载具解绑、工件解锁和已锁定工件列表。"""

from __future__ import annotations

import pandas as pd
import streamlit as st
from .. import display, client, common
from ..client import ApiError as ServiceError
from ..constants import LOCKED_WORKPIECES_SECTION
from .state import UNBIND_PENDING_KEY, UNBIND_SCAN_KEY, UNLOCK_ERROR_KEY, UNLOCK_TOKEN_KEY, _focus_scan_input
from .handlers import _clear_unbind_pending, _handle_unbind_scan, _handle_unlock_scan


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
