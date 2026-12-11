"""程序注册下载、删除和编辑器回调。"""

from __future__ import annotations

import json
import pandas as pd
import streamlit as st
from .. import master_data as master
from ... import client
from typing import Any
from .helpers import _increment_program_version


def _on_version_bump_change() -> None:
    """程序号或版本递增类型变化时，生成候选版本号。"""
    selected_code = st.session_state.get("create_version_program_code", "")
    bump = st.session_state.get("create_version_bump", "PATCH")
    versions = []
    for item in st.session_state.get("program_versions", []):
        if str(item.get("program_code", "")) == str(selected_code):
            versions.append(str(item.get("program_version", "")))
    st.session_state["create_version_no"] = _increment_program_version(versions, bump)


def _fill_create_version_manifest_hash() -> None:
    upload = st.session_state.get("create_version_manifest_file")
    if upload is None:
        return
    try:
        payload = json.loads(upload.getvalue().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        st.session_state["create_version_manifest_hash"] = ""
        return
    st.session_state["create_version_manifest_hash"] = str(
        payload.get("manifestHash") or ""
    ).strip().upper()


def _fill_manifest_hash_from_upload() -> None:
    """上传 manifest JSON 后自动回填 manifestHash 输入框。"""
    upload = st.session_state.get("upload_program_manifest")
    if upload is None:
        return
    try:
        payload = json.loads(upload.getvalue().decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        st.session_state["upload_manifest_hash_input"] = ""
        return
    st.session_state["upload_manifest_hash_input"] = str(
        payload.get("manifestHash") or ""
    ).strip().upper()


def _sync_program_selection(edited: pd.DataFrame | None, names: list[str]) -> None:
    """根据 data_editor 当前“下发”列值同步 program_selected_name。"""
    if edited is None or "下发" not in edited.columns:
        return
    checked = [
        str(row.get("program_id", "")) for _, row in edited.iterrows() if bool(row.get("下发"))
    ]
    current = st.session_state.get("program_selected_name")
    if checked:
        if current != checked[0]:
            st.session_state["program_selected_name"] = checked[0]
            st.rerun()
    elif current:
        st.session_state.pop("program_selected_name", None)
        st.rerun()


def _on_program_editor_change() -> None:
    """“选择”列单选：勾一行时自动取消其他行的勾选。"""
    edited = st.session_state.get("program_editor")
    if not isinstance(edited, dict):
        return
    edits = edited.get("edited_rows", {})
    names = st.session_state.get("_program_names", [])
    picked = None
    for row_idx, ch in edits.items():
        if ch.get("选择") is True and 0 <= int(row_idx) < len(names):
            picked = int(row_idx)
    if picked is None:
        return
    # 取消其他行的选择（保留其他字段的编辑）
    for i in range(len(names)):
        if i != picked and "选择" not in edits.get(i, {}):
            edits.setdefault(i, {})["选择"] = False
    st.session_state["program_selected_name"] = names[picked]


def _request_program_download() -> None:
    click = st.session_state.get("program_download_click")
    if click is None:
        return
    row = int(click["row"])
    programs = st.session_state.get("_download_programs", [])
    if 0 <= row < len(programs):
        st.session_state["pending_program_download"] = programs[row]


def _clear_pending_program_download() -> None:
    st.session_state.pop("pending_program_download", None)


@st.dialog("程序下载", icon=":material/download:", on_dismiss=_clear_pending_program_download)
def _confirm_program_download(row: dict[str, Any]) -> None:
    url = str(row.get("url") or "")
    st.caption("下载地址")
    st.code(url, language="text")
    if url:
        st.link_button("下载", url, type="primary", width="stretch")
    if st.button("关闭", key="close_program_download"):
        _clear_pending_program_download()
        st.rerun()


def _request_program_version_download() -> None:
    click = st.session_state.get("program_version_download_click")
    if click is None:
        return
    row = int(click["row"])
    rows = st.session_state.get("_download_versions", [])
    if 0 <= row < len(rows):
        st.session_state["pending_program_download"] = rows[row]


def _request_program_delete() -> None:
    """执行 request_program_delete。"""
    click = st.session_state.get("program_delete_click")
    if click is None:
        return
    row = int(click["row"])
    names = st.session_state.get("_program_names", [])
    if 0 <= row < len(names):
        st.session_state["pending_program_delete"] = names[row]


def _request_program_version_delete() -> None:
    """执行 request_program_version_delete。"""
    click = st.session_state.get("program_version_delete_click")
    if click is None:
        return
    row = int(click["row"])
    versions = st.session_state.get("_program_version_names", [])
    if 0 <= row < len(versions):
        st.session_state["pending_program_version_delete"] = versions[row]


def _clear_pending_program_delete() -> None:
    """执行 clear_pending_program_delete。"""
    st.session_state.pop("pending_program_delete", None)


@st.dialog("确认删除程序", icon=":material/delete_forever:", on_dismiss=_clear_pending_program_delete)
def _confirm_delete_program(prog: dict[str, Any]) -> None:
    """执行 confirm_delete_program。"""
    name = prog["program_name"]
    st.write(f"确定删除程序 **{name}** 及其所有版本吗？")
    st.caption("删除后该程序及其版本不再参与业务；历史记录会保留。")
    with st.container(horizontal=True, horizontal_alignment="left"):
        if st.button("取消", key="cancel_delete_program"):
            _clear_pending_program_delete()
            st.rerun()
        if st.button("确认删除", type="primary", key="confirm_delete_program"):
            st.session_state.programs = [q for q in st.session_state.programs if q["program_name"] != name]
            master.save_key("programs")
            st.session_state.program_versions = [
                v for v in st.session_state.get("program_versions", [])
                if str(v.get("program_id", "")) != str(prog.get("program_code", ""))
            ]
            master.save_key("program_versions")
            st.session_state.pop("program_selected_name", None)
            _clear_pending_program_delete()
            st.toast(f"已删除程序 {name}")
            st.rerun()


def _clear_pending_history_program_delete() -> None:
    """执行 clear_pending_history_program_delete。"""
    st.session_state.pop("pending_history_program_delete", None)


@st.dialog("确认删除程序版本", icon=":material/delete_forever:", on_dismiss=_clear_pending_history_program_delete)
def _confirm_delete_history_version(pending: dict[str, Any]) -> None:
    """执行 confirm_delete_history_version。"""
    st.write(f"确定删除程序 **{pending['program_name']}** 的版本 **{pending['version']}** 吗？")
    st.caption("被引用的版本将停用；未被引用时才物理删除。")
    with st.container(horizontal=True, horizontal_alignment="left"):
        if st.button("取消", key="cancel_delete_history_version"):
            _clear_pending_history_program_delete()
            st.rerun()
        if st.button("确认删除", type="primary", key="confirm_delete_history_version"):
            try:
                client.delete_program_version(int(pending["version_id"]))
            except Exception as exc:
                st.error(f"删除失败：{exc}")
                return
            _clear_pending_history_program_delete()
            st.toast("已处理该版本程序")
            st.rerun()


def _clear_pending_program_version_delete() -> None:
    """执行 clear_pending_program_version_delete。"""
    st.session_state.pop("pending_program_version_delete", None)


@st.dialog("确认删除程序版本", icon=":material/delete_forever:", on_dismiss=_clear_pending_program_version_delete)
def _confirm_delete_program_version(program_name: str, version: str) -> None:
    """执行 confirm_delete_program_version。"""
    st.write(f"确定删除程序 **{program_name}** 的版本 **{version}** 吗？")
    st.caption("被引用的版本将停用；未被引用时才物理删除。")
    with st.container(horizontal=True, horizontal_alignment="left"):
        if st.button("取消", key="cancel_delete_program_version"):
            _clear_pending_program_version_delete()
            st.rerun()
        if st.button("确认删除", type="primary", key="confirm_delete_program_version"):
            program_codes = {
                str(p.get("program_id", "")) for p in st.session_state.programs
                if p["program_name"] == program_name
            }
            st.session_state.programs = [
                p for p in st.session_state.programs
                if not (p["program_name"] == program_name and p["program_version"] == version)
            ]
            st.session_state.program_versions = [
                v for v in st.session_state.program_versions
                if not (
                    str(v.get("program_id", "")) in program_codes
                    and v["program_version"] == version
                )
            ]
            master.save_key("programs")
            master.save_key("program_versions")
            _clear_pending_program_version_delete()
            st.toast(f"已删除版本 {version}")
            st.rerun()
