"""Streamlit 页面公共组件：侧边栏、账号登录、权限、提示消息。"""

from __future__ import annotations

import streamlit as st


from .. import config
from .. import db
from .. import constants
from . import client
ROLE_EDIT = constants.ROLE_ENGINEER
ROLE_VIEW = constants.ROLE_OPERATOR
ROLE_ADMIN = constants.ROLE_ADMIN
ROLE_ENGINEER = constants.ROLE_ENGINEER
ROLE_OPERATOR = constants.ROLE_OPERATOR
ROLE_GUEST = constants.ROLE_GUEST
GUEST_USER = {
    "username": constants.USERNAME_GUEST,
    "role": constants.ROLE_GUEST,
    "display_name": "访客",
    "enabled": True,
}

_LOGIN_FOCUS_SCRIPT = """
<script>
(function () {
  const findInput = (key) =>
    document.querySelector('.st-key-' + key + ' input[data-testid="stTextInputField"]');
  const install = () => {
    const user = findInput("mes_login_username");
    const pwd = findInput("mes_login_password");
    if (!user || !pwd) return false;
    if (user.dataset.loginFocusReady === "1") return true;
    user.dataset.loginFocusReady = "1";
    user.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        event.stopPropagation();
        pwd.focus();
      }
    }, true);
    return true;
  };
  if (!install()) {
    window.setTimeout(install, 50);
  }
})();
</script>
"""

_PASSWORD_TOGGLE_CSS = """
<style>
[data-testid="stSidebar"] .st-key-mes_login_password button[aria-label="Show password"],
[data-testid="stSidebar"] .st-key-mes_login_password button[aria-label="Hide password"],
[data-testid="stSidebar"] .st-key-admin_new_password button[aria-label="Show password"],
[data-testid="stSidebar"] .st-key-admin_new_password button[aria-label="Hide password"],
[data-testid="stSidebar"] [class*="st-key-admin_password_"] button[aria-label="Show password"],
[data-testid="stSidebar"] [class*="st-key-admin_password_"] button[aria-label="Hide password"] {
  display: none !important;
}
</style>
"""


def init_session() -> None:
    """执行 init_session。"""
    st.session_state.setdefault("mes_user", GUEST_USER)
    st.session_state.setdefault("mes_operator", constants.USERNAME_GUEST)
    st.session_state.setdefault("mes_role", ROLE_GUEST)
    # 兼容注册页旧 role key：guest 按只读处理。
    st.session_state.setdefault("role", ROLE_VIEW)


def _login() -> None:
    """使用侧边栏输入的账号密码登录。"""
    username = str(st.session_state.get("mes_login_username", "") or "").strip()
    password = str(st.session_state.get("mes_login_password", "") or "")
    if not username or not password:
        st.error("请输入账号和密码")
        return
    try:
        user = client.login(username, password)
    except client.ApiError as exc:
        st.error(f"登录失败：{exc}")
        return
    st.session_state["mes_user"] = user
    st.session_state["mes_operator"] = user["username"]
    st.session_state["mes_role"] = user["role"]
    st.session_state["role"] = ROLE_EDIT if user["role"] in {ROLE_ADMIN, ROLE_ENGINEER} else ROLE_VIEW


def _render_login_form() -> None:
    """渲染登录表单：账号回车聚焦密码，密码回车提交。"""
    with st.form("mes_login_form", clear_on_submit=True, border=False, enter_to_submit=True):
        st.text_input("账号", key="mes_login_username")
        st.text_input(
            "密码",
            type="password",
            key="mes_login_password",
            autocomplete="off",
            icon="",
        )
        st.form_submit_button("登录", use_container_width=True, on_click=_login)
    st.html(_LOGIN_FOCUS_SCRIPT, unsafe_allow_javascript=True)


def _logout() -> None:
    """退出到访客身份。"""
    st.session_state["mes_user"] = GUEST_USER
    st.session_state["mes_operator"] = constants.USERNAME_GUEST
    st.session_state["mes_role"] = ROLE_GUEST
    st.session_state["role"] = ROLE_VIEW
    st.rerun()


def _render_account_admin() -> None:
    """admin 账号管理：新增、删除、设置角色和密码。"""
    with st.expander("账号管理", expanded=False):
        try:
            users = client.list_users()
        except client.ApiError as exc:
            st.error(f"读取账号失败：{exc}")
            return
        st.caption("现有账号")
        st.dataframe(
            [{"账号": u["username"], "角色": u["role"], "名称": u.get("display_name", "")} for u in users],
            hide_index=True,
            width="stretch",
            key="admin_user_list",
        )
        with st.form("admin_create_user", border=False):
            st.caption("新增账号")
            username = st.text_input("账号", key="admin_new_username")
            password = st.text_input(
                "密码", type="password", key="admin_new_password",
                autocomplete="off", icon="",
            )
            role = st.selectbox(
                "角色", [constants.ROLE_ENGINEER, constants.ROLE_OPERATOR],
                key="admin_new_role",
            )
            display_name = st.text_input("显示名称", key="admin_new_display")
            if st.form_submit_button("创建账号"):
                if not username.strip() or not password:
                    st.error("账号和密码不能为空")
                else:
                    try:
                        client.create_user(username.strip(), password, role, display_name.strip())
                        st.success("账号已创建")
                        st.rerun()
                    except client.ApiError as exc:
                        st.error(f"创建失败：{exc}")
        for target in users:
            if target["username"] in {constants.USERNAME_ADMIN, constants.USERNAME_GUEST}:
                continue
            with st.expander(f"管理 {target['username']}", expanded=False):
                new_role = st.selectbox(
                    "角色",
                    [constants.ROLE_ADMIN, constants.ROLE_ENGINEER, constants.ROLE_OPERATOR],
                    index=[constants.ROLE_ADMIN, constants.ROLE_ENGINEER, constants.ROLE_OPERATOR].index(target["role"]),
                    key=f"admin_role_{target['username']}",
                )
                if st.button("保存角色", key=f"admin_save_role_{target['username']}"):
                    try:
                        client.set_user_role(target["username"], new_role)
                        st.success("角色已保存")
                        st.rerun()
                    except client.ApiError as exc:
                        st.error(f"保存失败：{exc}")
                new_password = st.text_input(
                    "重置密码", type="password", key=f"admin_password_{target['username']}",
                    autocomplete="off", icon="",
                )
                if st.button("保存密码", key=f"admin_save_password_{target['username']}"):
                    if not new_password:
                        st.error("密码不能为空")
                    else:
                        try:
                            client.set_user_password(target["username"], new_password)
                            st.success("密码已重置")
                        except client.ApiError as exc:
                            st.error(f"重置失败：{exc}")
                if st.button("删除账号", key=f"admin_delete_{target['username']}"):
                    try:
                        client.delete_user(target["username"])
                        st.success("账号已删除")
                        st.rerun()
                    except client.ApiError as exc:
                        st.error(f"删除失败：{exc}")


def render_sidebar() -> None:
    """渲染sidebar。"""
    st.html(_PASSWORD_TOGGLE_CSS)
    user = current_user()
    st.sidebar.caption(f"当前用户：{user['username']}（{role_label(user['role'])}）")
    with st.sidebar.popover("账号", icon=":material/person:"):
        if user["role"] == ROLE_GUEST:
            _render_login_form()
            st.caption("访客：工位操作台和产品查询可完整操作，其他页面只读")
        else:
            if user["role"] == ROLE_ADMIN:
                _render_account_admin()
            st.button("退出登录", key="mes_logout_btn", on_click=_logout)
    st.sidebar.divider()
    st.sidebar.link_button(
        "FastAPI接口服务",
        f"{config.ui_api_base()}/docs",
        icon=":material/api:",
        width="stretch",
    )


def can_edit() -> bool:
    """执行 can_edit。"""
    role = current_role()
    editable = role in {ROLE_ADMIN, ROLE_ENGINEER, ROLE_GUEST}
    st.session_state["role"] = ROLE_EDIT if role in {ROLE_ADMIN, ROLE_ENGINEER} else ROLE_VIEW
    return editable


def can_edit_registered() -> bool:
    """注册/配置类页面是否可编辑；访客只读。"""
    return current_role() in {ROLE_ADMIN, ROLE_ENGINEER}


def current_user() -> dict:
    """返回当前登录用户；未登录返回访客。"""
    return dict(st.session_state.get("mes_user") or GUEST_USER)


def current_role() -> str:
    """返回当前角色。"""
    return str(current_user().get("role") or ROLE_GUEST)


def role_label(role: str) -> str:
    """角色中文显示名。"""
    return {
        ROLE_ADMIN: "管理员",
        ROLE_ENGINEER: "工程师",
        ROLE_OPERATOR: "只读操作员",
        ROLE_GUEST: "访客",
    }.get(role, role)


def operator() -> str:
    """执行 operator。"""
    return str(current_user().get("username") or constants.USERNAME_GUEST).strip()


def render_readonly_notice() -> None:
    """渲染readonly_notice。"""
    if not can_edit():
        st.info("当前为只读模式；工位操作台和产品查询除外。")


def flash(kind: str, message: str) -> None:
    """执行 flash。"""
    st.session_state["mes_flash"] = (kind, message)


def render_flash() -> None:
    """渲染flash。"""
    item = st.session_state.pop("mes_flash", None)
    if not item:
        return
    kind, message = item
    getattr(st, kind, st.info)(message)


def local_time(value) -> str:
    """把任意兼容时间转成本地统一展示。"""
    if not value:
        return "-"
    parsed = db.parse_ts(value)
    return db.format_time(parsed) if parsed else str(value)


def now_text() -> str:
    """返回当前统一时间字符串。"""
    return db.utc_now_iso()


def api_base() -> str:
    """执行 api_base。"""
    return config.api_public_base()


def show_error(error: str | None) -> None:
    """统一显示接口降级/失败提示。"""
    if error:
        st.error(f"⚠️ {error}（显示的是上次成功获取的数据）")


def service_error_message(exc: Exception) -> str:
    """执行 service_error_message。"""
    return str(exc)
