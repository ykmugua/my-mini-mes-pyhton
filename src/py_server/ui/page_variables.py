"""页面：开放性变量（三层结构；风格与前四个主数据页面一致）。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from . import display

from . import client, common
from .client import ApiError as ServiceError
from .pages.constants import (
    CREATE_VARIABLE_SECTION,
    PAGE_TITLE_VARIABLES,
    SAVE_VARIABLES_BUTTON,
    VARIABLE_LIST_SECTION,
)

DELETE_CLICK_KEY = "var_delete_click"
PENDING_DELETE_KEY = "pending_var_delete"


def _variable_frame(variables: list[dict], *, include_delete: bool) -> pd.DataFrame:
    """执行 variable_frame。"""
    records = []
    for item in variables:
        records.append({
            "路径": item["name"],
            "当前值": "" if item["value"] is None else str(item["value"]),
            "更新时间": common.local_time(item.get("updated_at")),
        })
    columns = ["路径", "当前值", "更新时间"]
    if include_delete:
        for record in records:
            record["删除"] = "删除"
        columns.append("删除")
    return pd.DataFrame(records, columns=columns)


def _variable_config(*, include_delete: bool) -> dict:
    """执行 variable_config。"""
    config = {
        "路径": st.column_config.TextColumn("路径", width="large", disabled=True),
        "当前值": st.column_config.TextColumn("当前值", width="medium"),
        "更新时间": st.column_config.TextColumn("更新时间", width="medium"),
    }
    if include_delete:
        config["删除"] = st.column_config.ButtonColumn(
            "删除", type="tertiary", on_click=_request_delete,
            key=DELETE_CLICK_KEY, width="small",
        )
    return config


def _request_delete() -> None:
    """执行 request_delete。"""
    click = st.session_state.get(DELETE_CLICK_KEY)
    if click is None:
        return
    names = st.session_state.get("_var_names", [])
    row = int(click["row"])
    if 0 <= row < len(names):
        st.session_state[PENDING_DELETE_KEY] = names[row]


def _clear_pending_delete() -> None:
    """执行 clear_pending_delete。"""
    st.session_state.pop(PENDING_DELETE_KEY, None)


@st.dialog("确认删除变量", icon=":material/delete_forever:", on_dismiss=_clear_pending_delete)
def _confirm_delete(name: str) -> None:
    """执行 confirm_delete。"""
    st.write(f"确定删除变量 **{name}** 吗？")
    st.caption("删除后设备将无法再读写该变量，操作不可撤销。")
    with st.container(horizontal=True, horizontal_alignment="left"):
        if st.button("取消", key="cancel_delete_var"):
            _clear_pending_delete()
            st.rerun()
        if st.button("确认删除", type="primary", key="confirm_delete_var"):
            try:
                client.delete_variable(name)
            except ServiceError as exc:
                st.error(str(exc))
            else:
                st.toast("变量已删除")
                _clear_pending_delete()
                st.rerun()


def _level_inputs(prefix: str, editable: bool, l1="", l2="", l3=""):
    """执行 level_inputs。"""
    a, b, c = st.columns(3)
    return (
        a.text_input("路径", value=l1, key=f"{prefix}_l1",
                     placeholder="例如 line1.status.ready", disabled=not editable),
        b.text_input("JSON 值", value=l2, key=f"{prefix}_l2",
                     placeholder='例如 "AUTO" / 12 / true / [1,2]', disabled=not editable),
        c.empty(),
    )


def _build_name(l1, l2, l3) -> str:
    """执行 build_name。"""
    return str(l1 or "").strip()


def _render_add_form(editable: bool) -> None:
    """执行 render_add_form。"""
    if not editable:
        return
    with st.form("var_create_form", clear_on_submit=False, border=False):
        l1, l2, l3 = _level_inputs("new_var", True)
        value = l2
        submitted = st.form_submit_button(CREATE_VARIABLE_SECTION, type="primary")
    name = _build_name(l1, l2, l3)
    if name:
        st.caption(f"将创建：`{name}`")
    if submitted:
        if not name:
            st.error("至少填写第一层组名")
        else:
            try:
                import json
                parsed = json.loads(value) if str(value).strip() else None
                client.add_variable(name, "", parsed)
            except ServiceError as exc:
                st.error(str(exc))
            else:
                st.toast("变量已新增")
                st.rerun()


def _apply_edits(edited: pd.DataFrame, originals: list[dict]) -> None:
    """把 data_editor 的当前值写回后端：路径只读，值按 JSON 解析。"""
    import json
    changed = 0
    for i, row in enumerate(edited.to_dict("records")):
        if i >= len(originals):
            continue
        old = originals[i]
        old_name = old["name"]
        new_value = row.get("当前值")
        old_value = "" if old["value"] is None else str(old["value"])
        value_changed = ("" if new_value is None else str(new_value)) != old_value
        if not value_changed:
            continue
        try:
            parsed = json.loads(new_value) if str(new_value).strip() else None
            client.set_variable(old_name, parsed, "")
            changed += 1
        except ServiceError as exc:
            st.error(f"{old_name} 保存失败：{exc}")
    if changed:
        st.toast(f"已保存 {changed} 个变量的修改")
        st.rerun()


def _render_list(editable: bool) -> None:
    """执行 render_list。"""
    variables, error = client.list_variables()
    common.show_error(error)
    variables = variables or []
    st.session_state["_var_names"] = [v["name"] for v in variables]
    if not variables:
        st.info("暂无变量，请在上方新增")
        return

    if editable:
        edited = display.data_editor(
            _variable_frame(variables, include_delete=True),
            column_config=_variable_config(include_delete=True),
            disabled=["更新时间"],
            hide_index=True, num_rows="fixed", width="stretch",
            alt="变量列表", key="var_editor",
        )
        if st.button(SAVE_VARIABLES_BUTTON, icon=":material/save:", type="primary", key="save_vars"):
            _apply_edits(edited, variables)
    else:
        display.dataframe(
            _variable_frame(variables, include_delete=False),
            column_config=_variable_config(include_delete=False),
            hide_index=True, width="stretch", alt="变量列表",
        )

    pending = st.session_state.get(PENDING_DELETE_KEY)
    if pending:
        _confirm_delete(pending)



def render() -> None:
    """执行 render。"""
    st.title(PAGE_TITLE_VARIABLES)
    st.caption("最多三层的组/子组/键结构；支持在列表中直接编辑；设备按完整路径读写。")
    common.render_flash()
    common.render_readonly_notice()
    editable = common.can_edit_registered()

    if editable:
        with st.container(border=True):
            st.subheader(CREATE_VARIABLE_SECTION)
            _render_add_form(editable)

    with st.container(border=True):
        st.subheader(VARIABLE_LIST_SECTION)
        _render_list(editable)

    with st.container(border=True):
        tab_tree, tab_api = st.tabs(["变量层级视图（JSON）", "接口示例"])
        with tab_tree:
            tree, terr = client.variables_tree()
            common.show_error(terr)
            st.json(tree or {})
        with tab_api:
            base = common.api_base()
            st.code(
                "# Read nested variable\n"
                f'curl "{base}/api/open-variables/query?path=line1.status.ready"\n\n'
                "# Write variable\n"
                f'curl -X PATCH "{base}/api/open-variables/update" \\\n'
                '  -H "Content-Type: application/json" \\\n'
                '  -d \'{"set":{"line1.status.ready":true}}\'\n',
                language="bash",
            )
