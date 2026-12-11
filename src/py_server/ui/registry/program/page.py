"""程序注册页面。"""

from __future__ import annotations

import pandas as pd
import streamlit as st
from .. import master_data as master
from ... import display, client
from ...constants import ACTIVE_PROGRAMS_SECTION, CREATE_PROGRAM_BUTTON, CREATE_PROGRAM_MODE_PROGRAM, CREATE_PROGRAM_MODE_VERSION, CREATE_PROGRAM_SECTION, DISABLE_PROGRAM_BUTTON, CREATE_PROGRAM_VERSION_BUTTON, DISABLE_PROGRAM_VERSION_BUTTON, DOWNLOAD_BUTTON, PROGRAM_VERSIONS_SECTION, SAVE_PROGRAM_BUTTON, SAVE_VERSION_DESCRIPTION_BUTTON
from ..program_options import available_program_versions
from pathlib import Path
from typing import Any
from .constants import COLUMN_ORDER_LOCK_SCRIPT
from .helpers import _download_href, _increment_program_version
from .callbacks import _clear_pending_program_delete, _confirm_delete_program, _confirm_delete_program_version, _confirm_program_download, _fill_create_version_manifest_hash, _on_program_editor_change, _on_version_bump_change, _request_program_delete, _request_program_version_delete, _request_program_version_download


def render_page() -> None:
    """程序注册页：新增 / 程序列表 / 历史程序。"""
    master.ensure_master_data()
    from .. import registry_helpers as helpers

    read_only = not helpers.is_editable()
    programs: list[dict[str, Any]] = st.session_state.programs
    program_versions: list[dict[str, Any]] = st.session_state.program_versions
    version_options = available_program_versions(programs, program_versions)

    # -------------------------------------------------------------------------
    # 区块 1：新增程序 / 新增版本（折叠表单）
    # -------------------------------------------------------------------------
    with st.container(border=True):
        with st.expander(CREATE_PROGRAM_SECTION, expanded=False):
            if read_only:
                st.info("只读角色不可新增程序或版本。")
            else:
                create_mode = st.segmented_control(
                    "新增类型",
                    options=[CREATE_PROGRAM_MODE_PROGRAM, CREATE_PROGRAM_MODE_VERSION],
                    default=CREATE_PROGRAM_MODE_PROGRAM,
                    key="create_program_mode",
                )
                if create_mode == CREATE_PROGRAM_MODE_PROGRAM:
                    code_col, name_col, enabled_col = st.columns([1.5, 2, 1], vertical_alignment="bottom")
                    program_code = code_col.text_input(
                        "程序号", key="create_program_code", placeholder="例如 PROG-001",
                    )
                    program_name = name_col.text_input(
                        "程序名", key="create_program_name", placeholder="例如 TEST_MAIN",
                    )
                    enabled_text = enabled_col.selectbox(
                        "启用", options=["是", "否"], key="create_program_enabled",
                    )
                    remark = st.text_input("备注", key="create_program_remark", placeholder="可选")
                    submitted = st.button(CREATE_PROGRAM_BUTTON, type="primary", key="create_program_button")
                    if submitted:
                        clean_code = program_code.strip()
                        clean_name = program_name.strip()
                        if not clean_code or not clean_name:
                            st.error("程序号和程序名不能为空")
                        elif any(
                            str(item.get("program_code", "")).casefold() == clean_code.casefold()
                            for item in programs
                        ):
                            st.error("程序号已存在，请使用唯一的程序号")
                        else:
                            try:
                                client.create_program(
                                    program_code=clean_code,
                                    program_name=clean_name,
                                    enabled=enabled_text == "是",
                                    remark=remark.strip(),
                                )
                            except client.ApiError as exc:
                                st.error(str(exc))
                            else:
                                master.reload_key("programs")
                                st.toast("程序已新增")
                                st.rerun()
                else:
                    program_options = sorted({
                        str(p.get("program_code", "")) for p in programs if p.get("program_code")
                    })
                    if not program_options:
                        st.info("请先新增程序")
                    else:
                        current_bump = st.session_state.get("create_version_bump", "PATCH")
                        current_code = st.session_state.get("create_version_program_code", program_options[0])
                        if not st.session_state.get("create_version_no"):
                            existing_versions = [
                                str(item.get("program_version", ""))
                                for item in program_versions
                                if str(item.get("program_code", "")) == str(current_code)
                            ]
                            st.session_state["create_version_no"] = _increment_program_version(
                                existing_versions, current_bump
                            )
                        prog_col, version_col, bump_col = st.columns([2, 2, 3], vertical_alignment="bottom")
                        selected_code = prog_col.selectbox(
                            "程序号", options=program_options, key="create_version_program_code",
                            on_change=_on_version_bump_change,
                        )
                        program_version = version_col.text_input(
                            "程序版本", key="create_version_no",
                            placeholder="例如 v1.2.0",
                        )
                        bump_col.radio(
                            "版本递增", options=["MAJOR", "MINOR", "PATCH"],
                            key="create_version_bump", horizontal=True,
                            on_change=_on_version_bump_change,
                        )
                        manifest_col, upload_btn_col = st.columns([5, 0.8], vertical_alignment="bottom")
                        manifest_hash = manifest_col.text_input(
                            "manifest-sha256", key="create_version_manifest_hash",
                            placeholder="上传 JSON 自动填入，也可手工填写",
                        )
                        with upload_btn_col:
                            with st.popover(
                                "上传 JSON", icon=":material/upload_file:", type="tertiary", width="content"
                            ):
                                st.caption("选择 manifest-sha256.json 后自动填入左侧输入框")
                                st.file_uploader(
                                    "manifest-sha256.json", type=["json"], accept_multiple_files=False,
                                    key="create_version_manifest_file", label_visibility="collapsed",
                                    on_change=_fill_create_version_manifest_hash,
                                )
                        version_description = st.text_input(
                            "版本说明", key="create_version_description",
                            placeholder="例如：修复型号切换后的参数缓存",
                        )
                        enabled_text = st.selectbox(
                            "启用", options=["是", "否"], key="create_version_enabled",
                        )
                        uploaded_file = st.file_uploader(
                            "程序压缩包", type=["zip", "7z"], accept_multiple_files=False,
                            key="create_version_file",
                        )
                        submitted = st.button(CREATE_PROGRAM_VERSION_BUTTON, type="primary", key="create_program_version_button")
                        if submitted:
                            clean_version = program_version.strip()
                            clean_manifest_hash = manifest_hash.strip().upper()
                            if not selected_code or not clean_version:
                                st.error("程序号和程序版本不能为空")
                            elif not clean_manifest_hash:
                                st.error("manifest-sha256 不能为空")
                            elif uploaded_file is None:
                                st.error("请选择要上传的程序压缩包")
                            else:
                                suffix = Path(uploaded_file.name).suffix.lower()
                                if suffix not in {".zip", ".7z"}:
                                    st.error("仅支持 .zip 或 .7z 压缩包")
                                else:
                                    try:
                                        result = client.publish_program_version(
                                            program_code=selected_code,
                                            program_version=clean_version,
                                            manifest_hash=clean_manifest_hash,
                                            version_description=version_description.strip(),
                                            enabled=enabled_text == "是",
                                            filename=uploaded_file.name,
                                            content=uploaded_file.getvalue(),
                                        )
                                    except client.ApiError as exc:
                                        st.error(str(exc))
                                    else:
                                        master.reload_key("programs")
                                        master.reload_key("program_versions")
                                        digest = str(result.get("manifest_hash") or "")[:16]
                                        st.toast(f"版本已新增，manifestHash={digest}…")
                                        st.rerun()    # -------------------------------------------------------------------------
    # 区块 2：当前运行程序（每行一个程序名，勾选后查看历史/编辑）
    # -------------------------------------------------------------------------
    with st.container(border=True, key="program_list_panel"):
        st.subheader(ACTIVE_PROGRAMS_SECTION)
        # 程序列表只显示 programs 主数据表中的字段；版本相关操作放到历史程序区
        latest_programs = sorted(programs, key=lambda p: str(p.get("program_code", "")))
        names = [str(p.get("program_code", "")) for p in latest_programs]
        st.session_state["_program_names"] = names

        frame = pd.DataFrame([{
            "选择": str(p.get("program_code", "")) == st.session_state.get("program_selected_name"),
            "program_code": str(p.get("program_code", "")),
            "program_name": str(p.get("program_name", "")),
            "enabled": bool(p.get("enabled", True)),
            "remark": str(p.get("remark", "")),
            DISABLE_PROGRAM_BUTTON: DISABLE_PROGRAM_BUTTON,
        } for p in latest_programs], columns=[
            "选择", "program_code", "program_name", "enabled", "remark",
            DISABLE_PROGRAM_BUTTON,
        ])
        st.session_state["_download_programs"] = [{
            "name": str(p.get("program_code", "")),
            "url": _download_href(p.get("download_url", "")),
        } for p in latest_programs]
        column_config = {
            "选择": st.column_config.CheckboxColumn("选择", default=False, width="small",
                                                   help="勾选后查看该程序历史版本"),
            "program_code": st.column_config.TextColumn("program_code", disabled=True, width=120),
            "program_name": st.column_config.TextColumn("program_name", required=True, width=180),
            "enabled": st.column_config.CheckboxColumn("enabled", default=True, width="small"),
            "remark": st.column_config.TextColumn("remark", width=320),
            DISABLE_PROGRAM_BUTTON: st.column_config.ButtonColumn(
                DISABLE_PROGRAM_BUTTON, type="tertiary", on_click=_request_program_delete,
                key="program_delete_click", width="small",
            ),
        }
        edited_programs: pd.DataFrame | None = None
        if read_only:
            readonly_config = dict(column_config)
            readonly_config.pop(DISABLE_PROGRAM_BUTTON, None)
            for editable_column in ("program_code", "program_name", "enabled", "remark"):
                base = column_config[editable_column]
                readonly_config[editable_column] = type(base)(**{**base.__dict__, "disabled": True}) if hasattr(base, "__dict__") else base
            edited_programs = display.data_editor(
                frame.drop(columns=[DISABLE_PROGRAM_BUTTON]), column_config=readonly_config,
                hide_index=True, num_rows="fixed", width="stretch",
                alt="程序列表只读列表", key="program_readonly_editor",
            )
            checked = [str(row["program_code"]) for _, row in edited_programs.iterrows() if bool(row.get("选择"))]
            cur = st.session_state.get("program_selected_name")
            if checked and cur != checked[0]:
                st.session_state["program_selected_name"] = checked[0]
                st.rerun()
            elif not checked and cur:
                st.session_state.pop("program_selected_name", None)
                st.rerun()
        else:
            edited_programs = display.data_editor(
                frame, column_config=column_config, hide_index=True, num_rows="fixed",
                width="stretch", alt="程序列表编辑器", key="program_editor",
                on_change=_on_program_editor_change,
            )
            # 只有"选择"列被编辑时才同步选中程序，避免改版本/启用时丢失编辑状态
            editor_state = st.session_state.get("program_editor")
            edits = editor_state.get("edited_rows", {}) if isinstance(editor_state, dict) else {}
            selection_edited = any("选择" in ch for ch in edits.values())
            if selection_edited:
                checked = [str(row["program_code"]) for _, row in edited_programs.iterrows() if bool(row.get("选择"))]
                cur = st.session_state.get("program_selected_name")
                if checked and cur != checked[0]:
                    st.session_state["program_selected_name"] = checked[0]
                    st.rerun()
                elif not checked and cur:
                    st.session_state.pop("program_selected_name", None)
                    st.rerun()
        # 直接保存列表里的编辑
        # 直接保存列表里的编辑
        if edited_programs is not None and not read_only:
            if st.button(SAVE_PROGRAM_BUTTON, icon=":material/save:", key="save_program_edits"):
                updated = []
                rename_error = ""
                for index, row in edited_programs.iterrows():
                    original = latest_programs[index]
                    code = str(row["program_code"]).strip()
                    name = str(row["program_name"]).strip()
                    remark = str(row["remark"] or "")
                    enabled = bool(row["enabled"])
                    if not code or not name:
                        rename_error = "程序号和程序名不能为空"
                        break
                    q = dict(original)
                    q["program_name"] = name
                    q["remark"] = remark
                    q["enabled"] = enabled
                    updated.append(q)
                if rename_error:
                    st.error(rename_error)
                else:
                    st.session_state.programs = updated
                    master.save_key("programs")
                    st.toast("程序修改已保存")
        # 删除程序（最后一列按钮触发，弹框确认）
        pending = st.session_state.get("pending_program_delete")
        if pending:
            target = next((q for q in programs if str(q.get("program_code", "")) == pending), None)
            if target is None:
                _clear_pending_program_delete()
            else:
                _confirm_delete_program(target)

        st.html(COLUMN_ORDER_LOCK_SCRIPT, unsafe_allow_javascript=True)
    # -------------------------------------------------------------------------
    # 区块 3：历史程序（勾选当前运行程序后显示其所有历史版本，新→老）
    # -------------------------------------------------------------------------
    with st.container(border=True):
        st.subheader(PROGRAM_VERSIONS_SECTION)
        selected = st.session_state.get("program_selected_name")
        if not names:
            st.info("暂无程序，请先在上方新增")
        elif not selected or selected not in names:
            st.info("请勾选上方“当前运行程序”左侧的下发勾选框查看历史程序")
        else:
                # 该程序的所有版本（新→老），按内部 program_id 外键筛选
                selected_program = next(
                    (p for p in programs if str(p.get("program_code", "")) == selected), None
                )
                version_items = []
                if selected_program is not None:
                    version_items = [
                        v for v in program_versions
                        if int(v.get("program_id", 0)) == int(selected_program.get("id", 0))
                    ]
                versions = sorted(
                    version_items,
                    key=lambda v: str(v["program_version"]), reverse=True,
                )
                st.session_state["_download_versions"] = []
                hist_frame = pd.DataFrame([{
                    "版本": v["program_version"],
                    "manifestHash": str(v.get("manifest_hash", ""))[:16],
                    "版本说明": v.get("version_description", ""),
                    DOWNLOAD_BUTTON: DOWNLOAD_BUTTON,
                    "SHA256": str(v.get("sha256", ""))[:16],
                    DISABLE_PROGRAM_VERSION_BUTTON: DISABLE_PROGRAM_VERSION_BUTTON,
                } for v in versions], columns=["版本", "manifestHash", "版本说明", "SHA256", DOWNLOAD_BUTTON, DISABLE_PROGRAM_VERSION_BUTTON])
                st.session_state["_download_versions"] = [{
                    "name": v["program_version"],
                    "url": _download_href(v.get("download_url", "")),
                } for v in versions]
                hist_config = {
                    "版本": st.column_config.TextColumn("版本", disabled=True),
                    "manifestHash": st.column_config.TextColumn("manifestHash", disabled=True),
                    "版本说明": st.column_config.TextColumn("版本说明", width="large"),
                            DOWNLOAD_BUTTON: st.column_config.ButtonColumn(
                        DOWNLOAD_BUTTON, type="tertiary", on_click=_request_program_version_download,
                        key="program_version_download_click", width="small",
                    ),
                    "SHA256": st.column_config.TextColumn("SHA256", disabled=True),
                    DISABLE_PROGRAM_VERSION_BUTTON: st.column_config.ButtonColumn(
                        DISABLE_PROGRAM_VERSION_BUTTON, type="tertiary", on_click=_request_program_version_delete,
                        key="program_version_delete_click", width="small",
                    ),
                }
                st.session_state["_program_version_names"] = [p["program_version"] for p in versions]
                st.session_state["_program_version_program"] = selected
                if read_only:
                    display.dataframe(
                        hist_frame.drop(columns=[DISABLE_PROGRAM_VERSION_BUTTON]), hide_index=True,
                        width="stretch", alt="历史程序版本列表",
                    )
                else:
                    edited_hist = display.data_editor(
                        hist_frame, column_config=hist_config, hide_index=True,
                        num_rows="fixed", width="stretch", alt="历史程序版本编辑器",
                        key="program_history_editor",
                    )
                    if st.button(SAVE_VERSION_DESCRIPTION_BUTTON, key="save_program_versions"):
                        descs = dict(zip(edited_hist["版本"], edited_hist["版本说明"]))
                        for p in programs:
                            if p["program_name"] == selected and p["program_version"] in descs:
                                p["version_description"] = descs[p["program_version"]]
                        st.session_state.programs = programs
                        master.save_key("programs")
                        for item in program_versions:
                            pid = next(
                                (q.get("program_code", "") for q in programs
                                 if q["program_name"] == selected and q["program_version"] == item["program_version"]),
                                None,
                            )
                            if pid is not None and item["program_version"] in descs:
                                item["version_description"] = descs[item["program_version"]]
                        st.session_state.program_versions = program_versions
                        master.save_key("program_versions")
                        st.toast("版本说明已保存")
                        st.rerun()
                    pending_download = st.session_state.get("pending_program_download")
                    if pending_download:
                        _confirm_program_download(pending_download)
                    pending_ver = st.session_state.get("pending_program_version_delete")
                    if pending_ver:
                        _confirm_delete_program_version(selected, pending_ver)
