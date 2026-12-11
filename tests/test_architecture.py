"""架构验收：domain 无框架依赖；repositories 之外无 SQL；ui 之外无直接 DB 访问。"""

from __future__ import annotations

import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "py_server"
FORBIDDEN = {"sqlalchemy", "fastapi", "streamlit", "sqlite3"}


def _dashboard_text() -> str:
    root = SRC / "ui" / "dashboard"
    return "\n".join(path.read_text(encoding="utf-8") for path in sorted(root.glob("*.py")))


def test_domain_has_no_framework_imports():
    for path in (SRC / "domain").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in FORBIDDEN, path
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in FORBIDDEN, path


def test_no_runtime_sql_outside_repositories():
    keywords = ("SELECT ", "INSERT ", "UPDATE ", "DELETE ", "CREATE TABLE", "ON CONFLICT")
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        if rel.startswith("repositories/") or rel == "engine.py":
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip().upper()
            assert not any(stripped.startswith(kw) for kw in keywords), (rel, lineno, line)


def test_ui_pages_only_import_client():
    """UI 层只能通过 client.py 走 HTTP，不允许直连数据层或 services。"""
    forbidden = (
        "repositories", "sqlite3", "sqlalchemy", "create_engine",
        "get_engine", "get_conn", "from .. import services",
        "from py_server import services", "from py_server.services",
    )
    ui_root = SRC / "ui"
    for path in ui_root.rglob("*.py"):
        if path.name == "client.py":
            continue
        text = path.read_text(encoding="utf-8")
        for kw in forbidden:
            assert kw not in text, (path.relative_to(SRC).as_posix(), kw)


def test_dashboard_config_static():
    """新看板静态配置：station_summary 查询、状态色、自动刷新。"""
    text = _dashboard_text()
    assert 'status_refresh_interval = "1s"' in text
    assert 'step_refresh_interval = "5s"' in text
    assert "DEFAULT_COLS = 6" in text
    assert "client.station_summary" in text
    for color in ("#888888", "#4287f5", "#28a745", "#dc3545", "#333333"):
        assert color in text
    assert "@st.fragment(run_every=status_refresh_interval)" in text
    assert "@st.fragment(run_every=step_refresh_interval)" in text
    assert "@st.fragment\ndef _render_one_card_fragment" in text
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.strip() == "def _render_cards_fragment() -> None:":
            previous = next(
                (item.strip() for item in reversed(lines[:index]) if item.strip()),
                "",
            )
            assert not previous.startswith("@st.fragment"), previous
    assert "redis" not in text.lower()


def test_dashboard_order_sort_uses_stable_component_and_no_immediate_rerun():
    """拖拽排序保存后不得重建整页，避免卡片闪烁。"""
    text = (SRC / "ui" / "dashboard" / "device.py").read_text(encoding="utf-8")
    start = text.index("def _render_display_order")
    section = text[start : text.index("def _render_cards_fragment", start)]
    assert 'key="dashboard_device_order_sort"' in section
    assert "st.rerun()" not in section


def test_dashboard_display_settings_live_in_device_page():
    """监控设备管理留在顶部，排序和卡片数移入设备页。"""
    page_text = (SRC / "ui" / "dashboard" / "page.py").read_text(encoding="utf-8")
    device_text = (SRC / "ui" / "dashboard" / "device.py").read_text(encoding="utf-8")
    statistics_text = (SRC / "ui" / "dashboard" / "statistics.py").read_text(encoding="utf-8")
    styles_text = (SRC / "ui" / "dashboard" / "styles.py").read_text(encoding="utf-8")
    assert 'with st.expander("监控设备管理"' in device_text
    assert "with tab_device:" in page_text
    tabs_at = page_text.index("st.tabs(")
    tabs_call = page_text[tabs_at:page_text.index("_render_fullscreen_overlay()", tabs_at)]
    assert 'on_change="rerun"' not in tabs_call
    assert ".open" not in tabs_call
    device_tab = page_text[page_text.index("with tab_device:"):page_text.index("with tab_step:")]
    assert "_render_display_order(devices)" in device_tab
    assert "_render_step_fragment()" in page_text
    assert "render_statistics()" in page_text
    step_section = statistics_text
    assert "统计区间" not in step_section
    assert "_range_caption" not in statistics_text
    assert "stat_time_query" not in page_text
    start = device_text.index("def _render_display_order")
    section = device_text[start : device_text.index("def _render_cards_fragment", start)]
    assert "st.expander(" not in section
    assert 'st.markdown("**显示设置**")' not in section
    assert "st.columns(" not in section
    assert "horizontal=True" in section
    assert "wrap=False" in section
    assert 'width="stretch"' in section
    assert "width=176" in section
    assert section.count('gap="xxsmall"') == 2
    assert 'st.caption("调整顺序")' in section
    assert 'st.caption("每行卡片数")' in section
    assert 'st.caption("全屏")' not in section
    assert 'label_visibility="collapsed"' in section
    assert 'width="stretch"' in section
    assert "st.html(_page_fullscreen_html(), unsafe_allow_javascript=True)" not in section
    overlay_at = page_text.index("_render_fullscreen_overlay()", page_text.index("st.tabs("))
    device_tab_at = page_text.index("with tab_device:", overlay_at)
    assert overlay_at < device_tab_at
    assert "st-key-dashboard_fullscreen_overlay" in styles_text
    assert "width:80px; min-width:80px; height:32px" in styles_text


def test_dashboard_devices_table_fields():
    """设备看板配置存于 mes.db 的 dashboard_devices 表。"""
    src = (SRC / "repositories" / "dashboard_device_repo.py").read_text(encoding="utf-8")
    assert "dashboard_devices" in src
    for field in ("device_id", "name", "step_no", "step_name", "enable", "sort_order"):
        assert field in src


def test_dashboard_repo_sql_excludes_untrusted():
    """验收 5：看板以测试记录为准，并按设备程序状态区分可信数据。"""
    from py_server.repositories import dashboard_repo
    import inspect

    src = inspect.getsource(dashboard_repo.snapshot)
    assert "trusted_records" in src
    assert "trusted_records" in src


def test_report_query_orchestration_lives_in_repository():
    """测试报告跨库扫描/筛选属于 repository；路由只做参数与响应。"""
    router = (SRC / "api" / "routers" / "ui" / "product_query.py").read_text(encoding="utf-8")
    store = (SRC / "repositories" / "report_query_store.py").read_text(encoding="utf-8")
    assert "report_query_store." in router
    assert "SELECT " not in router.upper()
    for name in ("report_engines", "filter_options", "query_reports", "latest_traycodes"):
        assert f"def {name}" in store


def test_no_unused_ui_thin_wrappers():
    """guards/sidebar 只是无人使用的 re-export，统一由 common 提供。"""
    assert not (SRC / "ui" / "guards.py").exists()
    assert not (SRC / "ui" / "sidebar.py").exists()
    assert not list((SRC / "ui" / "pages").glob("*.py"))
    assert (SRC / "ui" / "page_process_config.py").exists()
    assert (SRC / "ui" / "registry" / "registration_hub.py").exists()
    assert (SRC / "ui" / "constants.py").exists()


def test_registry_pages_share_common_helpers():
    """四类注册页必须复用同一套公共逻辑和常量。"""
    helper = (SRC / "ui" / "registry" / "registry_helpers.py").read_text(encoding="utf-8")
    constants = (SRC / "ui" / "constants.py").read_text(encoding="utf-8")
    for name in ("clean_text", "is_editable", "make_frame", "request_delete", "save_rows"):
        assert f"def {name}" in helper
    for name in ("ROLE_EDIT", "ROLE_VIEW", "ENABLED_OPTIONS", "EMPTY_TEXT_VALUES"):
        assert name in constants
    for page in ("device_registration.py", "tray_registration.py", "needle_bed_registration.py", "step_registration.py", "component_registration.py"):
        text = (SRC / "ui" / "registry" / page).read_text(encoding="utf-8")
        assert "registry_helpers" in text, page
        assert "from ..constants import" in text, page
    program_page = (SRC / "ui" / "registry" / "program" / "page.py").read_text(encoding="utf-8")
    assert "registry_helpers" in program_page
    assert "constants import" in program_page


def test_service_package_is_split_by_responsibility():
    """服务层按业务责任拆分，不再堆在单个 services.py。"""
    assert not (SRC / "services.py").exists()
    services = SRC / "services"
    assert (services / "__init__.py").exists()
    for name in ("common", "programs", "operations", "dashboard", "variables", "workpieces", "workbench", "flows"):
        assert (services / f"{name}.py").exists(), name


def test_large_ui_pages_live_in_packages_without_alias_files():
    """大页面直接由子包承载，不再保留重复别名文件。"""
    for alias, package in (
        ("ui/page_dashboard.py", "ui/dashboard"),
        ("ui/page_workbench.py", "ui/workbench"),
        ("ui/registry/program_registration.py", "ui/registry/program"),
    ):
        assert not (SRC / alias).exists(), alias
        assert (SRC / package / "__init__.py").exists(), package


def test_program_state_and_options_are_in_expected_modules():
    """程序状态与共享选项分别位于程序子包和注册公共模块。"""
    registry = SRC / "ui" / "registry"
    assert not (registry / "_mock_program_data.py").exists()
    assert not (registry / "program_state.py").exists()
    assert (registry / "program" / "state.py").exists()
    assert (registry / "program_options.py").exists()
