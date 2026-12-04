"""页面：产品查询（工件流转追溯 + 测试履历 + 测试报告查询）。"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from . import display

from . import client, common
from .client import ApiError as ServiceError
from .pages.constants import (
    PAGE_TITLE_PRODUCT_QUERY,
    QUERY_BUTTON,
    QUERY_CONDITIONS_SECTION,
    QUERY_RESULTS_SECTION,
    QUICK_SEARCH_HELP,
    SELECTED_TEST_RECORD_SECTION,
    TEST_HISTORY_SECTION,
    TEST_RECORD_DETAILS_SECTION,
)


def _result_caption(row_count: int) -> str:
    """查询后显示匹配到的结果条数。"""
    return f"当前筛选：{row_count} 条"


def _result_frame(results: list[dict]) -> pd.DataFrame:
    """工件流转查询：按 flow_product_overview 新字段顺序展示，隐藏内部主键/外键。"""
    columns = [
        "barcode",
        "component_code",
        "process_code",
        "flow_status",
        "current_step",
        "next_step",
        "tray_code",
        "tray_slot",
        "last_test_result",
        "last_test_device_code",
        "last_test_at",
        "last_event_type",
        "last_event_note",
        "updated_at",
    ]
    return pd.DataFrame([{key: row.get(key, "") for key in columns} for row in results], columns=columns)


def _report_query_frame(results: list[dict]) -> pd.DataFrame:
    """测试记录总览列表：按 test_records 新字段顺序展示。"""
    frame = pd.DataFrame([{
        "barcode": r.get("barcode") or "",
        "component_code": r.get("component_code") or "",
        "process_code": r.get("process_code") or "",
        "step_no": r.get("step_no") or "",
        "device_code": r.get("device_code") or "",
        "fixture_code": r.get("fixture_code") or "/",
        "unit_no": r.get("unit_no") or "",
        "program_name": r.get("program_name") or "",
        "program_version": r.get("program_version") or "",
        "test_execute_time": r.get("test_execute_time") or "",
        "test_long_time": r.get("test_long_time") or "",
        "result": r.get("result") or "",
        "is_final_report": str(r.get("is_final_report") or "false"),
        "fail_count": r.get("fail_count") or 0,
        "fail_test_steps": ", ".join(r.get("fail_test_steps") or []) if isinstance(r.get("fail_test_steps"), list) else str(r.get("fail_test_steps") or ""),
        "create_time": r.get("create_time") or "",
    } for r in results])
    return frame


def _render_report_query() -> None:
    """按业务快照字段查询测试报告。"""
    try:
        options = client.report_filter_options()
    except ServiceError as exc:
        st.error(f"读取测试报告筛选项失败：{exc}")
        return

    def opts(values):
        """执行 opts。"""
        return ["全部"] + sorted({str(v) for v in values if v not in (None, "")})

    barcode_options = opts(options.get("barcodes", []))
    product_options = opts(options.get("component_codes", []))
    fixturecode_options = opts(options.get("fixture_codes", []))
    with st.container(border=True):
        st.subheader(QUERY_CONDITIONS_SECTION)
        cached_rows = st.session_state.get("pq_report_rows", [])
        report_process_options = opts(options.get("process_codes") or [r.get("process_code") for r in cached_rows])
        c1, c2, c3, c4 = st.columns(4)
        report_barcode = c1.selectbox(
            "barcode", barcode_options, key="pq_report_barcode", persist_state="session",
        )
        report_product = c2.selectbox(
            "component_code", product_options, key="pq_report_product", persist_state="session",
        )
        report_process = c3.selectbox(
            "process_code", report_process_options, key="pq_report_process", persist_state="session",
        )
        report_fixture = c4.selectbox(
            "fixture_code", fixturecode_options, key="pq_report_fixture", persist_state="session",
        )
        with st.form("pq_report_query_form", border=False, enter_to_submit=True):
            report_quick = st.text_input(
                "快速搜索",
                key="pq_report_quick_search",
                type="search",
                help=QUICK_SEARCH_HELP,
                placeholder="跨字段搜索：设备、治具、程序、结果、报告编号等",
            )
            submitted = st.form_submit_button(
                QUERY_BUTTON,
                key="pq_report_query_btn",
                icon=":material/search:",
            )

    if submitted:
        try:
            rows = client.report_query(
                component_code=None if report_product == "全部" else report_product,
                process_code=None if report_process == "全部" else report_process,
                fixture_code=None if report_fixture == "全部" else report_fixture,
                barcode=None if report_barcode == "全部" else report_barcode,
                quick_search=report_quick,
            )
        except ServiceError as exc:
            st.error(f"查询测试报告失败：{exc}")
            return
        st.session_state["pq_report_rows"] = rows
        st.session_state["pq_report_filter_caption"] = _result_caption(len(rows))
        st.session_state.pop("pq_report_current", None)

    if "pq_report_rows" not in st.session_state:
        try:
            rows = client.report_query()
        except ServiceError as exc:
            st.error(f"读取测试报告失败：{exc}")
            rows = []
        st.session_state["pq_report_rows"] = rows
    rows = st.session_state.get("pq_report_rows", [])
    if not rows:
        with st.container(border=True):
            st.subheader(QUERY_RESULTS_SECTION)
            st.info("暂无匹配测试报告")
            return

    with st.container(border=True):
        st.subheader(QUERY_RESULTS_SECTION)
        if st.session_state.get("pq_report_filter_caption"):
            st.caption(st.session_state["pq_report_filter_caption"])
        event = display.dataframe(
            _report_query_frame(rows),
            hide_index=True,
            width="stretch",
            height=280,
            alt="按业务快照字段查询的测试记录列表",
            on_select="rerun",
            selection_mode="single-row",
            key="pq_report_result_table",
        )
    selection = event.selection.rows if hasattr(event, "selection") else []
    selected = None
    if selection:
        idx = selection[0]
        if isinstance(idx, int) and 0 <= idx < len(rows):
            selected = rows[idx]
            key = f"{selected.get('barcode')}|{selected.get('step_no')}|{selected.get('test_execute_time')}"
            st.session_state["pq_report_current"] = key
        else:
            st.session_state.pop("pq_report_current", None)
    else:
        st.session_state.pop("pq_report_current", None)
        st.session_state.pop("pq_report_detail_caption", None)
        st.session_state.pop("pq_report_details_caption", None)
    _render_selected_report_detail(selected)


def _render_selected_report_detail(selected: dict | None = None) -> None:
    """选中测试记录后，分两块显示测试记录总览和测试记录明细。"""
    if selected is None:
        return
    barcode = str(selected.get("barcode") or "")
    step_no = str(selected.get("step_no") or "") or None
    with st.container(border=True):
        st.subheader(SELECTED_TEST_RECORD_SECTION)
        st.caption(
            f"工件条码 {barcode} · 工序 {step_no or '默认'} · "
            f"来源 test_records"
        )
        st.session_state["pq_report_detail_caption"] = "选中的测试记录总览"
        display.dataframe(
            pd.DataFrame([{
                "barcode": selected.get("barcode") or "",
                "component_code": selected.get("component_code") or "",
                "process_code": selected.get("process_code") or "",
                "step_no": selected.get("step_no") or "",
                "device_code": selected.get("device_code") or "",
                "fixture_code": selected.get("fixture_code") or "/",
                "unit_no": selected.get("unit_no") or "",
                "program_name": selected.get("program_name") or "",
                "program_version": selected.get("program_version") or "",
                "test_execute_time": selected.get("test_execute_time") or "",
                "test_long_time": selected.get("test_long_time") or "",
                "result": selected.get("result") or "",
                "is_final_report": str(selected.get("is_final_report") or "false"),
                "fail_count": selected.get("fail_count") or 0,
                "fail_test_steps": ", ".join(selected.get("fail_test_steps") or []) if isinstance(selected.get("fail_test_steps"), list) else str(selected.get("fail_test_steps") or ""),
                "create_time": selected.get("create_time") or "",
            }]),
            hide_index=True,
            width="stretch",
            alt="选中的测试记录总览",
        )
        record_id = str(selected.get("record_id") or "")
        if not record_id:
            st.info("该测试记录暂无测试记录明细")
            return
        try:
            details = client.report_details(record_id, step_no)
        except ServiceError as exc:
            st.error(f"读取测试记录明细失败：{exc}")
            return
        if not details:
            st.info("该报告暂无明细")
            return
        detail_frame = pd.DataFrame(details)
        if "id" in detail_frame.columns:
            detail_frame = detail_frame.drop(columns=["id"])
        detail_frame.insert(0, "序号", range(1, len(detail_frame) + 1))
        st.session_state["pq_report_details_caption"] = "选中的测试记录明细"
    with st.container(border=True):
        st.subheader(TEST_RECORD_DETAILS_SECTION)
        display.dataframe(
            detail_frame,
            hide_index=True,
            width="stretch",
            alt="选中的测试记录明细",
        )


def _render_query() -> list[dict]:
    """查询 flow_product_overview；筛选项同样来自新版 Flow 表。"""
    with st.container(border=True):
        st.subheader(QUERY_CONDITIONS_SECTION)
        try:
            overview_rows = client.product_flow_overview()
        except ServiceError:
            overview_rows = []

        def opts(values):
            """执行 opts。"""
            return ["全部"] + sorted({str(v) for v in values if v not in (None, "")})

        products = opts([r.get("component_code") for r in overview_rows])
        process_codes = opts([r.get("process_code") for r in overview_rows])
        workpiece_options = opts([r.get("barcode") for r in overview_rows])
        traycodes = opts([r.get("tray_code") for r in overview_rows])

        c1, c2, c3, c4 = st.columns(4)
        workpiece = c1.selectbox("barcode", workpiece_options, key="pq_workpiece")
        product = c2.selectbox("component_code", products, key="pq_product")
        process_code = c3.selectbox("process_code", process_codes, key="pq_process_code")
        traycode = c4.selectbox("tray_code", traycodes, key="pq_traycode")
        with st.form("pq_flow_query_form", border=False, enter_to_submit=True):
            flow_quick = st.text_input(
                "快速搜索",
                key="pq_flow_quick_search",
                type="search",
                help=QUICK_SEARCH_HELP,
                placeholder="跨字段搜索：工序、状态、载具、设备、事件等",
            )
            query = st.form_submit_button(
                QUERY_BUTTON,
                key="pq_query_btn",
                icon=":material/search:",
            )

    # 结果常驻 session_state：首次进入自动加载全部；之后只在点“查询”时更新
    if "pq_results" not in st.session_state:
        st.session_state["pq_results"] = overview_rows

    if query:
        try:
            result_rows = client.product_flow_overview(
                barcode=None if workpiece == "全部" else workpiece,
                component_code=None if product == "全部" else product,
                process_code=None if process_code == "全部" else process_code,
                tray_code=None if traycode == "全部" else traycode,
                quick_search=flow_quick,
            )
            st.session_state["pq_results"] = result_rows
            st.session_state["pq_flow_filter_caption"] = _result_caption(len(result_rows))
            # 已选工件若仍在新结果中则保留；否则清掉，避免详情指向旧数据
            current = st.session_state.get("pq_current")
            ids = [r.get("barcode") or "" for r in st.session_state["pq_results"]]
            if current and current not in ids:
                st.session_state.pop("pq_current", None)
        except ServiceError as exc:
            st.error(f"查询失败：{exc}")
    return st.session_state["pq_results"]


def _render_results(results: list[dict]) -> None:
    """执行 render_results。"""
    with st.container(border=True):
        st.subheader(QUERY_RESULTS_SECTION)
        if not results:
            st.info("暂无结果，请调整查询条件")
            st.session_state.pop("pq_current", None)
            return
        if st.session_state.get("pq_flow_filter_caption"):
            st.caption(st.session_state["pq_flow_filter_caption"])
        frame = _result_frame(results)
        event = display.dataframe(
            frame,
            hide_index=True,
            width="stretch",
            height=260,
            alt="工件流转查询结果列表（点击行查看流转明细和测试履历）",
            on_select="rerun",
            selection_mode="single-row",
            key="pq_result_table",
        )
        rows = event.selection.rows if hasattr(event, "selection") else []
        if rows:
            idx = rows[0]
            if not isinstance(idx, int) or idx < 0 or idx >= len(results):
                st.session_state.pop("pq_current", None)
                st.rerun()
                return
            selected = results[idx].get("barcode") or ""
            if not selected:
                st.session_state.pop("pq_current", None)
                st.rerun()
                return
            if st.session_state.get("pq_current") != selected:
                st.session_state["pq_current"] = selected
                st.rerun()
        elif st.session_state.get("pq_current"):
            # 取消勾选：清掉暂存的选中条码，下方明细不再显示
            st.session_state.pop("pq_current", None)
            st.rerun()


def _render_test_history(tests: list[dict], barcode: str, step_no: str | None = None) -> None:
    """测试履历分两块：总览表（选中一条）+ 下方显示该条测试记录明细。"""
    # 上块：总览表
    st.markdown(f"**{TEST_HISTORY_SECTION}**")
    try:
        overview = client.report_index(barcode, step_no)
    except ServiceError as exc:
        st.error(f"读取总览失败：{exc}")
        overview = []
    if not overview:
        st.info("该工件暂无测试履历")
        return

    # 列顺序按新版 test_records 字段顺序
    ov_frame = pd.DataFrame([{
        "barcode": r.get("barcode") or "",
        "component_code": r.get("component_code") or "",
        "process_code": r.get("process_code") or "",
        "step_no": r.get("step_no") or "",
        "device_code": r.get("device_code") or "",
        "fixture_code": r.get("fixture_code") or "/",
        "unit_no": r.get("unit_no") or "",
        "program_name": r.get("program_name") or "",
        "program_version": r.get("program_version") or "",
        "test_execute_time": r.get("test_execute_time") or "",
        "test_long_time": r.get("test_long_time") or "",
        "result": r.get("result") or "",
        "is_final_report": str(r.get("is_final_report") or "false"),
        "fail_count": r.get("fail_count") or 0,
        "fail_test_steps": ", ".join(r.get("fail_test_steps") or []) if isinstance(r.get("fail_test_steps"), list) else str(r.get("fail_test_steps") or ""),
        "create_time": r.get("create_time") or "",
    } for r in overview])
    event = display.dataframe(
        ov_frame, hide_index=True, width="stretch", height=200,
        alt="测试报告总览列表（点击行查看明细）",
        on_select="rerun", selection_mode="single-row",
        key=f'pq_overview_{barcode}_{step_no or "all"}',
    )
    rows = event.selection.rows if hasattr(event, "selection") else []
    if not rows or not isinstance(rows[0], int) or not (0 <= rows[0] < len(overview)):
        st.info("请点击上方总览中的一行查看测试记录明细")
        return
    selected = overview[rows[0]]

    # 下块：测试记录明细
    st.markdown(f"**{TEST_RECORD_DETAILS_SECTION}**")
    try:
        details = client.report_details(str(selected.get("record_id") or ""), step_no)
    except ServiceError as exc:
        st.error(f"读取明细失败：{exc}")
        return
    if not details:
        st.info("该报告暂无明细")
        return
    # 列名完全来自数据库；只按当前顺序补一列自增 ID 在最前
    df = pd.DataFrame(details)
    if "id" in df.columns:
        df = df.drop(columns=["id"])
    df.insert(0, "序号", range(1, len(df) + 1))
    display.dataframe(df, hide_index=True, width="stretch", alt="测试记录明细列表（列来自数据库）")


def _render_product_flow(barcode: str | None = None) -> None:
    """按选中行条码列出对应流转明细。"""
    if not barcode:
        st.info("请先选择一条查询结果")
        return
    try:
        overview = client.product_flow_overview(barcode)
    except ServiceError as exc:
        st.error(f"读取工件流转总览失败：{exc}")
        return
    if not overview:
        st.info("暂无工件流转数据")
        return
    try:
        details = client.product_flow_details(barcode)
    except ServiceError as exc:
        st.error(f"读取具体流转失败：{exc}")
        return
    if not details:
        st.info("该工件暂无流转记录")
        return
    frame = pd.DataFrame(details)
    if "id" in frame.columns:
        frame = frame.drop(columns=["id"])
    if "workpiece_id" in frame.columns:
        frame = frame.drop(columns=["workpiece_id"])
    if "test_record_id" in frame.columns:
        frame = frame.drop(columns=["test_record_id"])
    display.dataframe(frame, hide_index=True, width="stretch", alt="工件具体流转记录")

def render() -> None:
    """执行 render。"""
    st.title(PAGE_TITLE_PRODUCT_QUERY)
    st.caption("按条件查询 flow_product_overview；选中行后显示流转明细和测试履历。")
    common.render_flash()
    common.render_readonly_notice()

    flow_tab, report_tab = st.tabs(
        ["工件流转查询", "测试报告查询"],
        key="pq_tabs",
        on_change="rerun",
    )
    if flow_tab.open:
        with flow_tab:
            results = _render_query()
            _render_results(results)

            current = st.session_state.get("pq_current")
            if current:
                with st.container(border=True):
                    st.subheader("流转明细")
                    _render_product_flow(current)
                with st.container(border=True):
                    st.subheader(TEST_HISTORY_SECTION)
                    try:
                        history_rows = client.report_index(current)
                    except ServiceError:
                        history_rows = []
                    try:
                        steps = {
                            str(x.get("step_no")): str(x.get("step_name") or "")
                            for x in client.step_options()
                        }
                    except ServiceError:
                        steps = {}
                    available_steps = sorted({
                        str(row.get("step_no") or "")
                        for row in history_rows
                        if str(row.get("step_no") or "")
                    }, key=lambda x: (not x.isdigit(), int(x) if x.isdigit() else x))
                    if available_steps:
                        hist_tabs = st.tabs(
                            [f"{no}-{steps.get(no, '')}".rstrip("-") for no in available_steps]
                        )
                        for idx, no in enumerate(available_steps):
                            with hist_tabs[idx]:
                                _render_test_history(history_rows, current, no)
                    else:
                        st.info("当前产品暂无测试履历数据")
                        _render_test_history([], current)

    if report_tab.open:
        with report_tab:
            _render_report_query()
