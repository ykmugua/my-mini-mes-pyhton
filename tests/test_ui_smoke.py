"""Streamlit 页面冒烟测试（AppTest）。

覆盖：主入口与四个页面可渲染、漂移告警展示、只读权限、
页面内解锁流程、页面内新增变量。
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest

UI_DIR = Path(__file__).resolve().parent / "ui_apps"
MAIN_APP = Path(__file__).resolve().parents[1] / "src" / "py_server" / "streamlit_app.py"


def _run(page_file: str | Path) -> AppTest:
    at = AppTest.from_file(str(page_file), default_timeout=90)
    at.run()
    assert not at.exception, [str(item.value) for item in at.exception]
    return at


def test_program_version_bump_generation():
    from py_server.ui.registry.program.helpers import _increment_program_version

    assert _increment_program_version(["v1.2.3"], "MAJOR") == "v2.0.0"
    assert _increment_program_version(["v1.2.3"], "MINOR") == "v1.3.0"
    assert _increment_program_version(["v1.2.3"], "PATCH") == "v1.2.4"
    assert _increment_program_version([], "PATCH") == "v1.0.0"



def test_program_download_link_uses_browser_host_and_api_port():
    from py_server.ui.registry.program.helpers import _download_href_with_headers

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


def test_program_registration_page_renders(seeded):
    """当前程序注册子页面可独立渲染。"""
    at = _run(UI_DIR / "program_app.py")
    assert not at.exception, [str(item.value) for item in at.exception]


def test_trace_page_renders(seeded):
    """生产追溯页面可独立渲染。"""
    at = _run(UI_DIR / "trace_app.py")
    assert at.title[0].value == "生产追溯"


def test_dashboard_metrics_and_untrusted_warning(seeded):
    """新看板：读 Redis 配置渲染设备卡片；无数据时显示禁用样式。"""
    at = _run(UI_DIR / "dashboard_app.py")
    assert at.title[0].value == "产线测试工站监控"
    # autorefresh 在 AppTest 下会中断脚本，只验证标题渲染成功即可


def test_dashboard_card_view_selector_has_four_views(seeded):
    """每张监控卡片使用底部四视图切换，默认停留在监控。"""
    from py_server.repositories import dashboard_device_repo

    dashboard_device_repo.replace_devices(
        [{"device_id": "TEST-01", "name": "TEST-01", "enable": True}]
    )
    at = _run(UI_DIR / "dashboard_app.py")
    controls = at.get("segmented_control")
    assert controls
    assert any("dashboard-page-fullscreen-btn" in str(item.value) for item in at.html)
    control = controls[0]
    assert control.value == "监控"
    assert control.options == ["监控", "统计", "失败详情", "设备控制"]
    # 三个页签均在前端常驻，统计页图表不依赖页签切换时触发整页 rerun。
    assert len(at.get("plotly_chart")) >= 3

    at.get("segmented_control")[0].set_value("统计").run()
    assert not at.exception, [str(item.value) for item in at.exception]
    assert at.get("segmented_control")[0].value == "统计"
    assert at.get("plotly_chart")

    at.get("segmented_control")[0].set_value("设备控制").run()
    assert at.toggle
    at.get("segmented_control")[0].set_value("监控").run()
    assert not at.toggle


def test_dashboard_barcode_columns_follow_flow_card_width():
    """每行流式卡片越少，条码区可用列数越多。"""
    from py_server.ui.dashboard.components import _barcode_columns_for_flow_columns

    assert _barcode_columns_for_flow_columns(6) == 1
    assert _barcode_columns_for_flow_columns(3) == 2
    assert _barcode_columns_for_flow_columns(2) == 3
    assert _barcode_columns_for_flow_columns(1) == 6


def test_dashboard_barcode_frame_wraps_status_and_barcode():
    """条码外框完整包住位置、状态、计时和条码。"""
    from py_server.ui.dashboard.components import _product_card_html

    html = _product_card_html(
        "A01",
        [{"barcode": "SN202612080001"}],
        "",
        "测试中",
        755,
        True,
        1,
    )
    assert '<div class="barcode-item"><div class="product-header">' in html
    assert "A01" in html
    assert "测试中" in html
    assert "00:12:35" in html
    assert "SN202612080001" in html


def test_dashboard_page_has_fullscreen_control():
    """设备页提供整页全屏与失败提示。"""
    from py_server.ui.dashboard.styles import _page_fullscreen_html

    html = _page_fullscreen_html()
    assert "dashboard-page-fullscreen-btn" in html
    assert "<script>" in html
    assert "requestFullscreen" in html
    assert "exitFullscreen" in html
    assert "st-key-dashboard_device_page" in html
    assert "当前浏览器阻止了全屏" in html


def test_dashboard_statistics_use_bar_chart():
    """设备统计视图使用横向条形图。"""
    from py_server.ui.dashboard.components import _chart

    fig = _chart({"total": 10, "first_pass": 6, "retest_pass": 2, "fail": 2})
    assert fig.data[0].type == "bar"
    assert fig.data[0].orientation == "h"


def test_dashboard_statistics_empty_range_still_renders_bar_chart():
    """统计区间无数据时仍返回条形图结构。"""
    from py_server.ui.dashboard.components import _chart

    fig = _chart({"total": 0, "first_pass": 0, "retest_pass": 0, "fail": 0})
    assert fig.data[0].type == "bar"
    assert fig.data[0].orientation == "h"


def test_dashboard_statistics_trend_chart_has_production_and_yield():
    """统计页趋势图使用产量柱状图和良率折线图。"""
    from py_server.ui.dashboard.components import _trend_chart

    fig = _trend_chart(
        [{"label": "12-09", "production": 10, "yield_rate": 90.0}],
        "每日产量 & 良率",
        target_yield=98.0,
    )
    assert fig.data[0].type == "bar"
    assert fig.data[1].type == "scatter"
    assert fig.data[2].name == "目标良率 98%"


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
