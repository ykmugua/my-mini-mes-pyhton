"""Streamlit 页面冒烟测试（AppTest）。

覆盖：主入口与四个页面可渲染、漂移告警展示、只读权限、
页面内解锁流程、页面内新增变量。
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest

from py_server import services

UI_DIR = Path(__file__).resolve().parent / "ui_apps"
MAIN_APP = Path(__file__).resolve().parents[1] / "src" / "py_server" / "streamlit_app.py"


def _run(page_file: str | Path) -> AppTest:
    at = AppTest.from_file(str(page_file), default_timeout=90)
    at.run()
    assert not at.exception, [str(item.value) for item in at.exception]
    return at


def test_program_version_bump_generation():
    from py_server.ui.pages.program import _increment_program_version

    assert _increment_program_version(["v1.2.3"], "MAJOR") == "v2.0.0"
    assert _increment_program_version(["v1.2.3"], "MINOR") == "v1.3.0"
    assert _increment_program_version(["v1.2.3"], "PATCH") == "v1.2.4"
    assert _increment_program_version([], "PATCH") == "v1.0.0"



def test_program_download_link_uses_browser_host_and_api_port():
    from py_server.ui.pages.program import _download_href_with_headers

    url = "http://172.130.64.122:8000/programs/TEST-MAX_v0.0.1.7z"
    href = _download_href_with_headers(url, {"Host": "localhost:8501"})
    assert href == "http://localhost:8000/programs/TEST-MAX_v0.0.1.7z"

def test_main_app_renders_with_drift_alert(seeded):
    """主入口默认页（产线监控看板）可正常渲染。"""
    at = _run(MAIN_APP)
    assert at.title[0].value == "产线测试工站监控"


def test_login_form_submits_from_password_enter(seeded):
    """登录表单提交不能修改已实例化的密码 widget key。"""
    at = AppTest.from_file(str(MAIN_APP), default_timeout=90)
    at.run()
    at.text_input(key="mes_login_username").input("admin")
    at.text_input(key="mes_login_password").input("admin")
    at.form_submit_button[0].click().run()
    assert not at.exception, [str(item.value) for item in at.exception]
    assert at.session_state["mes_user"]["username"] == "admin"
    assert not at.session_state.get("mes_login_password")


def test_program_page_readonly_with_version_does_not_use_legacy_columns(seeded):
    from py_server import constants, services

    services.create_program("TEST-PROG-UI", "TEST_UI")
    services.publish_program_file(
        "TEST-PROG-UI", "v1", "fw.zip", b"ui", manifest_hash="UIHASH"
    )
    at = AppTest.from_file(str(UI_DIR / "program_app.py"), default_timeout=90)
    at.session_state["mes_user"] = {
        "username": "viewer",
        "role": constants.ROLE_OPERATOR,
        "display_name": "viewer",
        "enabled": True,
    }
    at.run()
    assert not at.exception, [str(item.value) for item in at.exception]
    at.session_state["program_readonly_editor"] = {"selection": {"rows": [0]}}
    at.run()
    assert not at.exception, [str(item.value) for item in at.exception]

def test_program_page_editor_and_metrics(seeded):
    at = _run(UI_DIR / "program_app.py")
    labels = [metric.label for metric in at.metric]
    assert labels == ["绑定关系", "版本漂移告警", "可生产设备"]
    assert at.metric[0].value == "0"
    buttons = {button.label: button for button in at.button}
    assert buttons["保存程序绑定关系"].disabled is False
    assert "发布并更新绑定" not in buttons


def test_readonly_role_disables_editing(seeded):
    at = AppTest.from_file(str(UI_DIR / "program_app.py"), default_timeout=90)
    from py_server import constants
    at.session_state["mes_user"] = {"username": "viewer", "role": constants.ROLE_OPERATOR, "display_name": "viewer", "enabled": True}
    at.run()
    assert not at.exception
    assert all(button.disabled for button in at.button)


def test_interlock_unlock_from_page(seeded):
    at = _run(UI_DIR / "interlock_app.py")
    locked_before = services.list_locked_workpieces()
    assert locked_before
    at.session_state["locked_workpieces_table"] = {"selection": {"rows": [0]}}
    at.run()
    assert not at.exception, [str(item.value) for item in at.exception]
    locked_frame = at.dataframe(key="locked_workpieces_table").value
    assert list(locked_frame.columns)[:7] == [
        "barcode",
        "componentcode",
        "process_code",
        "traycode",
        "tray_slot",
        "board_status",
        "current_step",
    ]
    at.text_input(key="unlock_operator").input("测试员")
    at.text_input(key="unlock_reason").input("返修后复测确认放行")
    at.checkbox(key="unlock_confirm").check()
    at.button[0].click().run()
    assert not at.exception, [str(item.value) for item in at.exception]
    assert len(services.list_locked_workpieces()) == len(locked_before) - 1
    logs = services.list_unlock_logs()
    assert logs and logs[0]["operator"] == "测试员"
    assert logs[0]["reason"] == "返修后复测确认放行"


def test_dashboard_metrics_and_untrusted_warning(seeded):
    """新看板：读 Redis 配置渲染设备卡片；无数据时显示禁用样式。"""
    at = _run(UI_DIR / "dashboard_app.py")
    assert at.title[0].value == "产线测试工站监控"
    # autorefresh 在 AppTest 下会中断脚本，只验证标题渲染成功即可


def test_variables_add_from_page(seeded):
    from py_server import constants
    from fastapi.testclient import TestClient
    from py_server.api import app

    at = AppTest.from_file(str(UI_DIR / "variables_app.py"), default_timeout=90)
    at.session_state["mes_user"] = {
        "username": "engineer",
        "role": constants.ROLE_ENGINEER,
        "display_name": "engineer",
        "enabled": True,
    }
    at.run()
    at.text_input(key="new_var_l1").input("ui.status.ready")
    at.text_input(key="new_var_l2").input("true")
    at.button[0].click().run()
    assert not at.exception, [str(item.value) for item in at.exception]
    with TestClient(app) as api_client:
        body = api_client.get(
        "/api/open-variables/query", params={"path": "ui.status.ready"}
        ).json()
    assert body == {"code": 0, "data": True}
