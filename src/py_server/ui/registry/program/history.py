"""程序版本历史表格。"""

from __future__ import annotations

import pandas as pd
import streamlit as st
from ... import display, client
from ...constants import PROGRAM_HISTORY_MANAGEMENT_SECTION
from .callbacks import _confirm_delete_history_version


def _render_program_history(read_only: bool, programs: list[dict]) -> None:
    """程序历史管理：选择程序名，列表按新→老展示版本，可删除指定版本。"""
    st.subheader(PROGRAM_HISTORY_MANAGEMENT_SECTION)
    pending = st.session_state.get("pending_history_program_delete")
    if pending:
        _confirm_delete_history_version(pending)
        return
    names = sorted({p["program_name"] for p in programs})
    if not names:
        st.info("暂无程序，请先上传程序")
        return
    selected = st.selectbox("选择程序名", names, key="history_program_name")
    history = client.program_history(selected)
    if not history:
        st.info("该程序暂无版本记录")
        return
    frame = pd.DataFrame([
        {
            "版本": item["program_version"],
            "版本说明": item.get("version_description") or "",
            "SHA256": (item.get("sha256") or "")[:16] + "…",
            "所属工序": str(item.get("step_no") or ""),
            "下载地址": item.get("download_url") or "",
        }
        for item in history
    ])
    display.dataframe(frame, hide_index=True, width="stretch", alt="程序历史版本列表")
    if read_only:
        return
    version_items = [item for item in history if item.get("version_id") is not None]
    ids = [int(item["version_id"]) for item in version_items]
    if not ids:
        st.info("该程序暂无可操作的版本记录")
        return
    versions = [item["program_version"] for item in version_items]
    choice = st.selectbox(
        "选择要删除的版本",
        options=ids,
        format_func=lambda pid: f"{versions[ids.index(pid)]}（ID {pid}）" if pid in ids else str(pid),
        key="history_delete_choice",
    )
    if st.button("删除该版本", type="secondary", icon=":material/delete:", key="history_delete_btn"):
        st.session_state["pending_history_program_delete"] = {
            "program_name": selected,
            "version_id": int(choice),
            "version": versions[ids.index(int(choice))] if int(choice) in ids else str(choice),
        }
