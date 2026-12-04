"""产品查询展示规则测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest

UI_DIR = Path(__file__).resolve().parent / "ui_apps"

def test_result_table_ignores_stale_selection_index(client, seeded, monkeypatch):
    from py_server.ui import page_product_query

    class FakeEvent:
        class Selection:
            rows = [999]

        selection = Selection()

    monkeypatch.setattr(page_product_query.st, "dataframe", lambda *args, **kwargs: FakeEvent())

    class NullContext:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

    monkeypatch.setattr(page_product_query.st, "subheader", lambda *args, **kwargs: None)
    monkeypatch.setattr(page_product_query.st, "info", lambda *args, **kwargs: None)
    monkeypatch.setattr(page_product_query.st, "rerun", lambda *args, **kwargs: None)
    st_session = page_product_query.st.session_state
    st_session["pq_current"] = "SN202611180001"
    page_product_query._render_results([{"barcode": "SN202611180001"}])
    assert st_session.get("pq_current") is None

def test_product_query_uses_flow_product_overview_new_fields(client, seeded):
    flow_row = next(
        row
        for row in client.get("/api/ui/product/flow-overview").json()
        if row["barcode"] == "SN202611180001"
    )
    assert "tray_code" in flow_row
    assert "flow_status" in flow_row

    at = AppTest.from_file(
        str(UI_DIR / "product_query_app.py"),
        default_timeout=90,
    ).run()
    assert not at.exception, [str(item.value) for item in at.exception]
    frame = at.dataframe[0].value
    row = frame[frame["barcode"] == "SN202611180001"].iloc[0]
    assert row["tray_code"] == flow_row["tray_code"]
    assert "id" not in frame.columns
    assert "workpiece_id" not in frame.columns
    assert not [c for c in frame.columns if c.endswith("_id")]
    assert list(frame.columns).index("tray_slot") == list(frame.columns).index("tray_code") + 1

    detail = client.get("/api/ui/product/flow-details", params={"barcode": "SN202611180001"}).json()
    assert detail
    assert "id" not in detail[0]
    assert "workpiece_id" not in detail[0]
    expected_detail_columns = [
        "process_code", "event_type", "from_step", "to_step",
        "flow_status_after", "device_code", "traycode", "tray_slot", "operator",
        "test_record_id", "note", "occurred_at",
    ]
    assert list(detail[0].keys()) == expected_detail_columns

    at_detail = AppTest.from_file(str(UI_DIR / "product_query_app.py"), default_timeout=90).run()
    at_detail.session_state["pq_current"] = "SN202611180001"
    at_detail.run()
    assert not at_detail.exception, [str(item.value) for item in at_detail.exception]


def test_report_query_by_product_and_step_reads_unified_db(client, seeded):
    options = client.get("/api/ui/product/report-filter-options").json()
    step_values = {row["step_no"]: row for row in options["steps"]}
    assert step_values["1"]["source_table"] == "test_records"
    assert "L120201091" in options["component_codes"]

    response = client.get(
        "/api/ui/product/report-query",
        params={"component_code": "L120201091"},
    )
    assert response.status_code == 200
    rows = response.json()
    assert rows
    assert {row["source_table"] for row in rows} == {"test_records"}
    assert {row["component_code"] for row in rows} == {"L120201091"}
    assert len(rows) >= 0

    at = AppTest.from_file(
        str(UI_DIR / "product_query_app.py"),
        default_timeout=90,
    ).run()
    assert not at.exception, [str(item.value) for item in at.exception]
    assert [tab.label for tab in at.tabs] == [
        "工件流转查询",
        "测试报告查询",
    ]
    at.session_state["pq_tabs"] = "测试报告查询"
    at.run()
    assert not at.exception, [str(item.value) for item in at.exception]
    labels = [select.label for select in at.selectbox]
    for label in [
        "barcode",
        "component_code",
        "process_code",
        "fixture_code",
    ]:
        assert label in labels
    assert at.text_input(key="pq_report_quick_search").label == "快速搜索"
    at.selectbox(key="pq_report_product").select("L120201091")
    fixture_options = [option for option in at.selectbox(key="pq_report_fixture").options if option != "全部"]
    if fixture_options:
        at.selectbox(key="pq_report_fixture").select(fixture_options[0])
    at.form_submit_button(key="pq_report_query_btn").click().run()
    assert not at.exception, [str(item.value) for item in at.exception]
    report_table = at.dataframe(key="pq_report_result_table")
    assert list(report_table.value.columns) == [
        "barcode", "component_code", "process_code", "step_no",
        "device_code", "fixture_code", "unit_no", "program_name", "program_version",
        "test_execute_time", "test_long_time", "result", "is_final_report",
        "fail_count", "fail_test_steps", "create_time",
    ]
    # 查询按钮只在点击的 rerun 为 True；后续 rerun 保留结果表但不显示旧详情。
    at.run()
    assert not at.exception, [str(item.value) for item in at.exception]
    assert at.dataframe(key="pq_report_result_table").value.shape[0] >= 1
    assert at.session_state.get("pq_report_detail_caption") is None
    assert at.session_state.get("pq_report_details_caption") is None


def test_ui_client_exposes_report_details():
    from py_server.ui import client

    assert callable(client.report_details)

def test_quick_search_expression_and_result_count():
    from py_server.quick_search import matches
    from py_server.ui.page_product_query import _result_caption
    from py_server.repositories.flow_store import FLOW_SEARCH_FIELDS

    row = {"barcode": "123", "component_code": "S100", "process_code": "P1"}
    assert matches('(barcode=="123" || barcode=="345") && (component_code!="S100")', row, FLOW_SEARCH_FIELDS) is False
    row2 = {"barcode": "123", "component_code": "C100", "process_code": "P1"}
    assert matches('(barcode=="123" || barcode=="345") && (component_code!="S100")', row2, FLOW_SEARCH_FIELDS) is True
    assert matches("345", row2, FLOW_SEARCH_FIELDS) is False
    assert matches("barcode = 123", row, FLOW_SEARCH_FIELDS) is True
    assert matches('barcode=""', {"barcode": ""}, FLOW_SEARCH_FIELDS) is True
    assert matches('barcode=""', row, FLOW_SEARCH_FIELDS) is False
    assert matches("(barcode = 123 || barcode = 345) && (component_code != S100)", row2, FLOW_SEARCH_FIELDS) is True
    assert _result_caption(2) == "当前筛选：2 条"

