"""程序注册页面：维护程序主数据与版本。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from .. import display

from . import master_data as master
from .. import client
from ..constants import (
    ACTIVE_PROGRAMS_SECTION,
    CREATE_PROGRAM_BUTTON,
    CREATE_PROGRAM_MODE_PROGRAM,
    CREATE_PROGRAM_MODE_VERSION,
    CREATE_PROGRAM_SECTION,
    DISABLE_PROGRAM_BUTTON,
    CREATE_PROGRAM_VERSION_BUTTON,
    DISABLE_PROGRAM_VERSION_BUTTON,
    DOWNLOAD_BUTTON,
    PROGRAM_HISTORY_MANAGEMENT_SECTION,
    PROGRAM_HISTORY_SECTION,
    PROGRAM_VERSIONS_SECTION,
    SAVE_PROGRAM_BUTTON,
    SAVE_VERSION_DESCRIPTION_BUTTON,
)

from ._mock_program_data import (
    available_program_versions,
    enabled_steps,
    next_program_code,
    program_version_description,
    step_by_no,
    step_label,
)

PULL_LOG_COLUMNS = ["时间", "设备", "产品型号", "程序版本", "SHA256"]
STATUS_LOG_COLUMNS = ["时间", "设备", "产品型号", "上报版本", "可信", "原因"]
COLUMN_ORDER_LOCK_SCRIPT = """
<script>
(() => {
  let attempts = 0;

  const attachColumnOrderLock = () => {
    const scope = document.querySelector(".st-key-program_list_panel");
    const scroller = scope?.querySelector(".dvn-scroller");
    if (!scroller) {
      if (attempts++ < 40) {
        window.setTimeout(attachColumnOrderLock, 50);
      }
      return;
    }
    if (scroller.dataset.columnOrderLocked === "true") {
      return;
    }
    scroller.dataset.columnOrderLocked = "true";

    let dragStart = null;
    let dragMoved = false;
    let suppressClick = false;

    scroller.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) {
        return;
      }
      const rect = scroller.getBoundingClientRect();
      const inHeader = event.clientY - rect.top <= 42;
      const isResizeHandle = scroller.style.cursor === "col-resize";
      dragStart = inHeader && !isResizeHandle
        ? { x: event.clientX, y: event.clientY }
        : null;
      dragMoved = false;
    }, true);

    scroller.addEventListener("pointermove", (event) => {
      if (!dragStart) {
        return;
      }
      if (Math.hypot(event.clientX - dragStart.x, event.clientY - dragStart.y) > 4) {
        dragMoved = true;
      }
      if (dragMoved) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }, true);

    const finishPointerInteraction = (event) => {
      if (dragStart && dragMoved) {
        suppressClick = true;
      }
      dragStart = null;
      dragMoved = false;
    };
    scroller.addEventListener("pointerup", finishPointerInteraction, true);
    scroller.addEventListener("pointercancel", finishPointerInteraction, true);
    scroller.addEventListener("click", (event) => {
      if (suppressClick) {
        event.preventDefault();
        event.stopImmediatePropagation();
        suppressClick = false;
      }
    }, true);
  };

  attachColumnOrderLock();

})();
</script>
"""


def _download_href_with_headers(url: Any, headers: dict[str, Any] | None) -> str:
    """根据浏览器请求头把数据库下载地址转成可点击的 FastAPI 地址。"""
    text = _text(url)
    if not text:
        return ""
    path = ""
    for marker in ("/programs/", "/program-manifests/"):
        index = text.find(marker)
        if index >= 0:
            path = text[index:]
            break
    if not path:
        return text
    headers = headers or {}
    host = _text(headers.get("Host")) or _text(headers.get("host"))
    if not host:
        return path
    if host.startswith("["):
        ipv6_end = host.find("]")
        hostname = host[: ipv6_end + 1] if ipv6_end >= 0 else host
    else:
        hostname = host.rsplit(":", 1)[0] if ":" in host else host
    from ... import config

    scheme = _text(headers.get("X-Forwarded-Proto")) or _text(headers.get("x-forwarded-proto")) or "http"
    return f"{scheme}://{hostname}:{config.api_port()}{path}"


def _download_href(url: Any) -> str:
    """把数据库下载地址转成当前浏览器可访问的 FastAPI 地址。"""
    try:
        import streamlit as st

        return _download_href_with_headers(url, dict(st.context.headers))
    except Exception:
        return _download_href_with_headers(url, None)

def _text(value: Any) -> str:
    """执行 text。"""
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    text = str(value).strip()
    return "" if text.lower() in {"nan", "none", "nat"} else text


def _integer(value: Any) -> int | None:
    """执行 integer。"""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None




def _pull_log_frame(records: list[dict[str, Any]]) -> pd.DataFrame:
    """执行 pull_log_frame。"""
    rows = []
    for item in records:
        sha256 = _text(item.get("sha256"))
        rows.append(
            {
                "时间": _text(item.get("pulled_at")),
                "设备": _text(item.get("device_id")),
                "产品型号": _text(item.get("product")),
                "程序版本": _text(item.get("program_version")),
                "SHA256": f"{sha256[:16]}…" if sha256 else "",
            }
        )
    return pd.DataFrame(rows, columns=PULL_LOG_COLUMNS)


def _status_log_frame(records: list[dict[str, Any]]) -> pd.DataFrame:
    """执行 status_log_frame。"""
    rows = []
    for item in records:
        rows.append(
            {
                "时间": _text(item.get("reported_at")),
                "设备": _text(item.get("device_id")),
                "产品型号": _text(item.get("product")),
                "上报版本": _text(item.get("reported_version")),
                "可信": "是" if item.get("trusted") else "否",
                "原因": _text(item.get("reason")),
            }
        )
    return pd.DataFrame(rows, columns=STATUS_LOG_COLUMNS)


def _validate_program_rows(
    rows: list[dict[str, Any]],
    current: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    version_options: list[str],
    program_versions: list[dict[str, Any]],
) -> tuple[
    list[dict[str, Any]] | None,
    list[dict[str, Any]] | None,
    str | None,
]:
    """执行 validate_program_rows。"""
    current_by_id = {str(item.get("program_code", "")): item for item in current}
    valid_steps = {str(item["step_no"]) for item in steps}
    updated: list[dict[str, Any]] = []
    updated_versions = [{**item} for item in program_versions]
    used_names: set[str] = set()

    for row in rows:
        program_code = _text(row.get("程序号"))
        if not program_code:
            continue
        program = current_by_id.get(program_code)
        if program is None:
            return None, None, "程序记录已变化，请刷新页面后重试"

        name = _text(row.get("程序名"))
        version = _text(row.get("程序版本"))
        step_no = _text(row.get("所属工序"))
        sha_display = _text(row.get("SHA256"))
        if not name or not version:
            return None, None, "程序名和程序版本不能为空"
        if version not in version_options:
            return None, None, "请选择有效的程序版本"
        if step_no not in valid_steps:
            return None, None, "请选择有效的所属工序"
        if name.casefold() in used_names:
            return None, None, "程序名不能重复"
        used_names.add(name.casefold())

        original_sha = str(program["sha256"])
        sha256 = original_sha if sha_display == original_sha[:16] else sha_display
        if not sha256:
            return None, None, "SHA256 不能为空"

        entered_description = _text(row.get("版本说明"))
        if version != str(program["program_version"]):
            version_description = program_version_description(
                current, program_versions, program_code, version
            ) or entered_description
        else:
            version_description = entered_description

        _upsert_version_description(
            updated_versions, program_code, version, version_description
        )

        updated.append(
            {
                **program,
                "program_name": name,
                "program_version": version,
                "sha256": sha256,
                "step_no": str(step_no),
                "version_description": version_description,
            }
        )

    if not updated:
        return None, None, "至少需要保留一条程序记录"
    return updated, updated_versions, None


def _upsert_version_description(
    program_versions: list[dict[str, Any]],
    program_code: int | str,
    version: str,
    description: str,
    sha256: str = "",
    download_url: str = "",
) -> None:
    """执行 upsert_version_description。"""
    for item in program_versions:
        if (
            str(item.get("program_code", "")) == str(program_code)
            and item["program_version"] == version
        ):
            item["version_description"] = description
            if sha256:
                item["sha256"] = sha256
            if download_url:
                item["download_url"] = download_url
            return
    program_versions.append(
        {
            "program_code": program_code,
            "program_version": version,
            "version_description": description,
            "sha256": sha256,
            "download_url": download_url,
        }
    )


def _read_components(edited: pd.DataFrame) -> list[str]:
    """执行 read_components。"""
    return [
        component_no
        for value in edited.get("component_no", pd.Series(dtype="string")).tolist()
        if (component_no := _text(value))
    ]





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


def _increment_program_version(versions: list[str], bump: str) -> str:
    """按 MAJOR/MINOR/PATCH 生成下一个语义化版本号。"""
    major = minor = patch = 0
    found = False
    pattern = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
    for version in versions:
        match = pattern.match(str(version).strip())
        if match:
            found = True
            major = max(major, int(match.group(1)))
            minor = max(minor, int(match.group(2)))
            patch = max(patch, int(match.group(3)))
    if not found:
        return "v1.0.0"
    if bump == "MAJOR":
        major, minor, patch = major + 1, 0, 0
    elif bump == "MINOR":
        minor, patch = minor + 1, 0
    else:
        patch += 1
    return f"v{major}.{minor}.{patch}"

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

def render_page() -> None:
    """程序注册页：新增 / 程序列表 / 历史程序。"""
    master.ensure_master_data()
    from . import registry_helpers as helpers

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
