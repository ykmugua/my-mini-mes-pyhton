"""生产总览、六个统计详情视图与统一筛选布局。"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .. import client, display


VIEW_KEY = "dashboard_statistics_detail_view"
PRESET_KEY = "dashboard_statistics_preset"
PRESET_APPLIED_KEY = "dashboard_statistics_preset_applied"
DATE_KEY = "dashboard_statistics_date_range"

VIEW_TITLES = {
    "production": "总生产数详情",
    "pass": "合格数量详情",
    "fail": "不良数量详情",
    "products": "产品型号占比详情",
    "devices": "设备产量排行详情",
    "failures": "不良原因统计详情",
}


def _view() -> str:
    return str(st.session_state.get(VIEW_KEY) or "overview")


def _open_view(view: str) -> None:
    st.session_state[VIEW_KEY] = view


def _format_number(value: float | int | None, digits: int = 0) -> str:
    number = float(value or 0)
    return f"{number:,.{digits}f}"


def _daily_rows(stats: dict) -> list[dict]:
    return list(stats.get("daily") or [])


def _line_chart(
    rows: list[dict],
    series: list[tuple[str, str, str]],
    *,
    title: str,
) -> go.Figure:
    labels = [str(row.get("label") or "") for row in rows]
    fig = go.Figure()
    for key, name, color in series:
        fig.add_scatter(
            x=labels,
            y=[int(row.get(key) or 0) for row in rows],
            name=name,
            mode="lines+markers",
            line=dict(color=color, width=2),
        )
    fig.update_layout(
        title=dict(text=title, font=dict(size=14)),
        height=280,
        margin=dict(l=20, r=20, t=42, b=24),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.12, x=0),
        yaxis=dict(rangemode="tozero"),
    )
    return fig


def _bar_chart(
    labels: list[str],
    values: list[int],
    *,
    title: str,
    color: str,
    height: int = 280,
) -> go.Figure:
    fig = go.Figure(
        go.Bar(
            x=labels,
            y=values,
            marker_color=color,
            text=values,
            textposition="outside",
        )
    )
    fig.update_layout(
        title=dict(text=title, font=dict(size=14)),
        height=height,
        margin=dict(l=20, r=20, t=42, b=24),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        yaxis=dict(rangemode="tozero"),
    )
    return fig


def _pie_chart(labels: list[str], values: list[int], *, title: str) -> go.Figure:
    fig = go.Figure(
        go.Pie(labels=labels, values=values, hole=0.55, textinfo="label+percent")
    )
    fig.update_layout(
        title=dict(text=title, font=dict(size=14)),
        height=280,
        margin=dict(l=8, r=8, t=42, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
    )
    return fig


def _render_chart(fig: go.Figure, alt: str, *, key: str | None = None) -> None:
    st.plotly_chart(
        fig,
        width="stretch",
        config={"displayModeBar": False},
        alt=alt,
        key=key,
    )


def _render_metric_cards(cards: list[tuple[str, str, str | None]]) -> None:
    """指标卡片；value 后第三项为可点击详情视图。"""
    columns = st.columns(len(cards), gap="small")
    for index, (label, value, target_view) in enumerate(cards):
        with columns[index]:
            with st.container(border=True, height="stretch"):
                st.metric(label, value)
                if target_view:
                    st.button(
                        "查看详情",
                        key=f"statistics_metric_{target_view}_{index}",
                        on_click=_open_view,
                        args=(target_view,),
                        width="stretch",
                    )


def _render_table(
    rows: list[dict],
    columns: list[str],
    *,
    key: str,
    filename: str,
) -> None:
    frame = pd.DataFrame(rows)
    if frame.empty:
        st.info("当前筛选条件下暂无数据")
        return
    frame = frame[[column for column in columns if column in frame.columns]]
    query = st.text_input("搜索明细", key=f"{key}_search", placeholder="输入关键字筛选")
    if query.strip():
        mask = frame.astype(str).apply(
            lambda column: column.str.contains(query.strip(), case=False, na=False)
        ).any(axis=1)
        frame = frame[mask]
    display.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        alt=f"{filename}明细表",
        key=f"{key}_table",
    )
    st.download_button(
        "导出 CSV",
        frame.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"{filename}.csv",
        mime="text/csv",
        key=f"{key}_download",
    )


def _date_range_for_preset(preset: str, today: date) -> tuple[date, date]:
    if preset == "今日":
        return today, today
    if preset == "昨日":
        day = today - timedelta(days=1)
        return day, day
    if preset == "近30天":
        return today - timedelta(days=29), today
    return today - timedelta(days=6), today


def _render_filters(options: dict) -> dict:
    today = date.today()
    st.markdown("### 生产总览")
    st.caption("实时掌握生产动态，辅助生产决策")
    time_cols = st.columns([3, 2], vertical_alignment="bottom")
    with time_cols[0]:
        preset = st.segmented_control(
            "时间快捷筛选",
            ["今日", "昨日", "近7天", "近30天", "自定义"],
            default="近7天",
            key=PRESET_KEY,
            label_visibility="collapsed",
        )
    preset = str(preset or "近7天")
    if preset != "自定义" and st.session_state.get(PRESET_APPLIED_KEY) != preset:
        st.session_state[DATE_KEY] = _date_range_for_preset(preset, today)
        st.session_state[PRESET_APPLIED_KEY] = preset
    if DATE_KEY not in st.session_state:
        st.session_state[DATE_KEY] = _date_range_for_preset(preset, today)

    with time_cols[1]:
        selected_range = st.date_input(
            "统计日期",
            format="YYYY-MM-DD",
            key=DATE_KEY,
        )
    if isinstance(selected_range, tuple) and len(selected_range) >= 2:
        start_date, end_date = selected_range
    elif isinstance(selected_range, tuple) and selected_range:
        start_date = end_date = selected_range[0]
    else:
        start_date = end_date = selected_range

    process_codes = options.get("process_codes") or []
    component_codes = options.get("component_codes") or []
    step_options = {
        f"{item['step_no']} · {item.get('step_name') or ''}".rstrip(" ·"): item["step_no"]
        for item in options.get("steps") or []
    }
    device_options = {
        f"{item.get('device_name') or item['device_code']} ({item['device_code']})": item["device_code"]
        for item in options.get("devices") or []
    }
    filter_cols = st.columns(4)
    selected_process = filter_cols[0].selectbox(
        "工艺", ["全部"] + process_codes, key="dashboard_statistics_process"
    )
    selected_component = filter_cols[1].selectbox(
        "产品型号", ["全部"] + component_codes, key="dashboard_statistics_component"
    )
    selected_step = filter_cols[2].selectbox(
        "工序", ["全部"] + list(step_options), key="dashboard_statistics_step"
    )
    selected_device = filter_cols[3].selectbox(
        "设备", ["全部"] + list(device_options), key="dashboard_statistics_device"
    )
    return {
        "start_date": start_date,
        "end_date": end_date,
        "process_code": None if selected_process == "全部" else selected_process,
        "component_code": None if selected_component == "全部" else selected_component,
        "step_no": None if selected_step == "全部" else step_options[selected_step],
        "device_code": device_options.get(selected_device),
    }


def _load_snapshot(filters: dict) -> dict:
    years = sorted({filters["start_date"].year, filters["end_date"].year})
    return client.dashboard_statistics(
        monthly_start_year=years[0],
        monthly_end_year=years[-1],
        daily_start_date=filters["start_date"].isoformat(),
        daily_end_date=filters["end_date"].isoformat(),
        hourly_date=filters["end_date"].isoformat(),
        process_code=filters["process_code"],
        component_code=filters["component_code"],
        step_no=filters["step_no"],
        device_code=filters["device_code"],
    )


def _render_overview(stats: dict) -> None:
    metrics = stats.get("range_metrics") or {}
    _render_metric_cards(
        [
            ("总生产数", _format_number(metrics.get("production")), "production"),
            ("合格数量", _format_number(metrics.get("pass_count")), "pass"),
            ("不良数量", _format_number(metrics.get("fail_count")), "fail"),
        ]
    )
    daily = _daily_rows(stats)
    products = stats.get("products") or []
    devices = stats.get("devices") or []
    failures = stats.get("failures") or []

    chart_cols = st.columns(3)
    with chart_cols[0]:
        st.button("查看产品型号详情", on_click=_open_view, args=("products",), width="stretch")
        _render_chart(
            _pie_chart(
                [str(row.get("component_code") or "") for row in products],
                [int((row.get("range") or {}).get("production") or 0) for row in products],
                title="产品型号占比",
            ),
            "产品型号产量占比饼图",
            key="statistics_product_pie",
        )
    with chart_cols[1]:
        st.button("查看设备排行详情", on_click=_open_view, args=("devices",), width="stretch")
        device_rows = sorted(
            devices,
            key=lambda row: -int((row.get("range") or {}).get("production") or 0),
        )[:10]
        _render_chart(
            _bar_chart(
                [str(row.get("device_name") or row.get("device_code") or "") for row in device_rows],
                [int((row.get("range") or {}).get("production") or 0) for row in device_rows],
                title="各设备产量排行",
                color="#3b82f6",
            ),
            "各设备产量排行条形图",
            key="statistics_device_bar",
        )
    with chart_cols[2]:
        st.button("查看不良原因详情", on_click=_open_view, args=("failures",), width="stretch")
        failure_rows = failures[:8]
        _render_chart(
            _bar_chart(
                [str(row.get("reason") or "") for row in failure_rows],
                [int(row.get("count") or 0) for row in failure_rows],
                title="不良原因统计",
                color="#f59e0b",
            ),
            "不良原因统计条形图",
            key="statistics_failure_bar",
        )

    _render_chart(
        _line_chart(
            daily,
            [("production", "总生产数", "#3b82f6"), ("pass_count", "合格数", "#22c55e"), ("fail_count", "不良数", "#ef4444")],
            title="生产趋势分析",
        ),
        "每日总生产、合格与不良数量趋势",
        key="statistics_overview_trend",
    )


def _render_detail_header(view: str) -> None:
    st.button("← 返回生产总览", on_click=_open_view, args=("overview",))
    st.subheader(VIEW_TITLES[view])
    st.caption(f"MES 生产总览 / {VIEW_TITLES[view]}")


def _device_table_rows(stats: dict, metric_key: str) -> list[dict]:
    rows = []
    for row in stats.get("devices") or []:
        metrics = row.get("range") or {}
        rows.append(
            {
                "设备": row.get("device_name") or row.get("device_code") or "",
                "生产数": int(metrics.get("production") or 0),
                "合格数": int(metrics.get("pass_count") or 0),
                "不良数": int(metrics.get("fail_count") or 0),
                "合格率": f"{float(metrics.get('yield_rate') or 0):.2f}%",
                "当前指标": int(metrics.get(metric_key) or 0),
            }
        )
    return rows


def _product_table_rows(stats: dict, metric_key: str) -> list[dict]:
    rows = []
    for row in stats.get("products") or []:
        metrics = row.get("range") or {}
        rows.append(
            {
                "产品型号": row.get("component_code") or "",
                "生产数": int(metrics.get("production") or 0),
                "合格数": int(metrics.get("pass_count") or 0),
                "不良数": int(metrics.get("fail_count") or 0),
                "合格率": f"{float(metrics.get('yield_rate') or 0):.2f}%",
                "当前指标": int(metrics.get(metric_key) or 0),
            }
        )
    return rows


def _render_production_detail(stats: dict) -> None:
    metrics = stats.get("range_metrics") or {}
    products = stats.get("products") or []
    devices = stats.get("devices") or []
    daily_count = len(_daily_rows(stats)) or 1
    _render_metric_cards(
        [
            ("总生产数量", _format_number(metrics.get("production")), None),
            ("涉及产品型号", _format_number(len(products)), None),
            ("涉及设备", _format_number(len(devices)), None),
            ("日均生产数量", _format_number((metrics.get("production") or 0) / daily_count, 1), None),
        ]
    )
    daily = _daily_rows(stats)
    _render_chart(
        _line_chart(daily, [("production", "生产数量", "#3b82f6")], title="每日生产数量趋势"),
        "每日生产数量趋势",
    )
    device_rows = sorted(devices, key=lambda row: -int((row.get("range") or {}).get("production") or 0))
    product_rows = sorted(products, key=lambda row: -int((row.get("range") or {}).get("production") or 0))
    cols = st.columns(2)
    with cols[0]:
        _render_chart(
            _bar_chart(
                [str(row.get("device_name") or row.get("device_code") or "") for row in device_rows],
                [int((row.get("range") or {}).get("production") or 0) for row in device_rows],
                title="各设备生产数量",
                color="#3b82f6",
            ),
            "各设备生产数量条形图",
        )
    with cols[1]:
        _render_chart(
            _bar_chart(
                [str(row.get("component_code") or "") for row in product_rows],
                [int((row.get("range") or {}).get("production") or 0) for row in product_rows],
                title="各产品型号生产数量",
                color="#60a5fa",
            ),
            "各产品型号生产数量条形图",
        )
    production_rows = [
        {
            "设备": row.get("device_name") or row.get("device_code") or "",
            "产品型号": row.get("component_code") or "",
            "生产数": int(row.get("production") or 0),
            "合格数": int(row.get("pass_count") or 0),
            "不良数": int(row.get("fail_count") or 0),
            "合格率": f"{float(row.get('yield_rate') or 0):.2f}%",
        }
        for row in stats.get("production_rows") or []
    ]
    _render_table(production_rows, ["设备", "产品型号", "生产数", "合格数", "不良数", "合格率"], key="statistics_production", filename="总生产数明细")


def _render_pass_detail(stats: dict) -> None:
    metrics = stats.get("range_metrics") or {}
    _render_metric_cards(
        [
            ("合格总数", _format_number(metrics.get("pass_count")), None),
            ("合格率", f"{float(metrics.get('yield_rate') or 0):.2f}%", None),
            ("生产总数", _format_number(metrics.get("production")), None),
            ("不良数量", _format_number(metrics.get("fail_count")), None),
        ]
    )
    _render_chart(
        _line_chart(_daily_rows(stats), [("pass_count", "合格数量", "#22c55e")], title="每日合格数量趋势"),
        "每日合格数量趋势",
    )
    device_rows = sorted(stats.get("devices") or [], key=lambda row: -int((row.get("range") or {}).get("pass_count") or 0))
    product_rows = sorted(stats.get("products") or [], key=lambda row: -int((row.get("range") or {}).get("pass_count") or 0))
    cols = st.columns(2)
    with cols[0]:
        _render_chart(
            _bar_chart(
                [str(row.get("device_name") or row.get("device_code") or "") for row in device_rows],
                [int((row.get("range") or {}).get("pass_count") or 0) for row in device_rows],
                title="各设备合格数量排行",
                color="#22c55e",
            ),
            "各设备合格数量排行条形图",
        )
    with cols[1]:
        _render_chart(
            _bar_chart(
                [str(row.get("component_code") or "") for row in product_rows],
                [int((row.get("range") or {}).get("pass_count") or 0) for row in product_rows],
                title="各产品型号合格数量排行",
                color="#4ade80",
            ),
            "各产品型号合格数量排行条形图",
        )
    _render_table(_device_table_rows(stats, "pass_count"), ["设备", "生产数", "合格数", "不良数", "合格率"], key="statistics_pass", filename="合格数量明细")


def _render_fail_detail(stats: dict) -> None:
    metrics = stats.get("range_metrics") or {}
    failures = stats.get("failures") or []
    fail_rate = (float(metrics.get("fail_count") or 0) / float(metrics.get("production") or 1) * 100) if metrics.get("production") else 0.0
    _render_metric_cards(
        [
            ("不良总数", _format_number(metrics.get("fail_count")), None),
            ("不良率", f"{fail_rate:.2f}%", None),
            ("涉及设备", _format_number(len(stats.get("failure_by_device") or [])), None),
            ("主要不良原因", str((failures[0] or {}).get("reason") or "--") if failures else "--", None),
        ]
    )
    _render_chart(
        _line_chart(_daily_rows(stats), [("fail_count", "不良数量", "#ef4444")], title="每日不良数量趋势"),
        "每日不良数量趋势",
    )
    cols = st.columns(2)
    with cols[0]:
        device_rows = stats.get("failure_by_device") or []
        _render_chart(
            _bar_chart(
                [str(row.get("device_code") or "") for row in device_rows],
                [int(row.get("fail_count") or 0) for row in device_rows],
                title="各设备不良数量排行",
                color="#ef4444",
            ),
            "各设备不良数量排行条形图",
        )
    with cols[1]:
        product_rows = sorted(stats.get("products") or [], key=lambda row: -int((row.get("range") or {}).get("fail_count") or 0))
        _render_chart(
            _bar_chart(
                [str(row.get("component_code") or "") for row in product_rows],
                [int((row.get("range") or {}).get("fail_count") or 0) for row in product_rows],
                title="不同产品型号的不良数量",
                color="#f87171",
            ),
            "不同产品型号不良数量条形图",
        )
    _render_table(stats.get("failure_records") or [], ["time", "device_code", "component_code", "barcode", "test_item"], key="statistics_fail", filename="不良记录")


def _render_products_detail(stats: dict) -> None:
    metrics = stats.get("range_metrics") or {}
    products = sorted(stats.get("products") or [], key=lambda row: -int((row.get("range") or {}).get("production") or 0))
    top = products[0] if products else {}
    top_metrics = top.get("range") or {}
    total = int(metrics.get("production") or 0)
    top_share = (float(top_metrics.get("production") or 0) / total * 100) if total else 0.0
    _render_metric_cards(
        [
            ("产品型号总数", _format_number(len(products)), None),
            ("产品总生产数", _format_number(total), None),
            ("产量最高型号", str(top.get("component_code") or "--"), None),
            ("最高型号占比", f"{top_share:.2f}%", None),
        ]
    )
    cols = st.columns(2)
    with cols[0]:
        _render_chart(
            _pie_chart(
                [str(row.get("component_code") or "") for row in products],
                [int((row.get("range") or {}).get("production") or 0) for row in products],
                title="各型号生产数量占比",
            ),
            "各型号生产数量占比饼图",
        )
    with cols[1]:
        fig = go.Figure()
        for row in products:
            daily = row.get("daily") or []
            fig.add_scatter(
                x=[item.get("label") for item in daily],
                y=[int(item.get("production") or 0) for item in daily],
                mode="lines+markers",
                name=str(row.get("component_code") or ""),
            )
        fig.update_layout(
            title=dict(text="各型号每日生产趋势", font=dict(size=14)),
            height=280,
            margin=dict(l=20, r=20, t=42, b=24),
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            legend=dict(orientation="h", y=1.12, x=0),
        )
        _render_chart(fig, "各产品型号每日生产趋势折线图")
    _render_table(_product_table_rows(stats, "production"), ["产品型号", "生产数", "合格数", "不良数", "合格率"], key="statistics_products", filename="产品型号统计")


def _render_devices_detail(stats: dict) -> None:
    devices = sorted(stats.get("devices") or [], key=lambda row: -int((row.get("range") or {}).get("production") or 0))
    metrics = stats.get("range_metrics") or {}
    top = devices[0] if devices else {}
    avg = float(metrics.get("production") or 0) / len(devices) if devices else 0.0
    _render_metric_cards(
        [
            ("设备总数", _format_number(len(devices)), None),
            ("总生产数量", _format_number(metrics.get("production")), None),
            ("最高产量设备", str(top.get("device_name") or top.get("device_code") or "--"), None),
            ("平均设备产量", _format_number(avg, 1), None),
        ]
    )
    _render_chart(
        _bar_chart(
            [str(row.get("device_name") or row.get("device_code") or "") for row in devices],
            [int((row.get("range") or {}).get("production") or 0) for row in devices],
            title="各设备产量排行",
            color="#3b82f6",
        ),
        "各设备产量排行条形图",
    )
    fig = go.Figure()
    for row in devices:
        daily = row.get("daily") or []
        fig.add_scatter(
            x=[item.get("label") for item in daily],
            y=[int(item.get("production") or 0) for item in daily],
            mode="lines+markers",
            name=str(row.get("device_name") or row.get("device_code") or ""),
        )
    fig.update_layout(
        title=dict(text="各设备每日产量趋势", font=dict(size=14)),
        height=300,
        margin=dict(l=20, r=20, t=42, b=24),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.12, x=0),
    )
    _render_chart(fig, "各设备每日产量趋势折线图")
    _render_table(_device_table_rows(stats, "production"), ["设备", "生产数", "合格数", "不良数", "合格率"], key="statistics_devices", filename="设备产量统计")


def _render_failures_detail(stats: dict) -> None:
    metrics = stats.get("range_metrics") or {}
    failures = stats.get("failures") or []
    fail_rate = (float(metrics.get("fail_count") or 0) / float(metrics.get("production") or 1) * 100) if metrics.get("production") else 0.0
    _render_metric_cards(
        [
            ("不良总数量", _format_number(metrics.get("fail_count")), None),
            ("不良原因种类", _format_number(len(failures)), None),
            ("最高频原因", str((failures[0] or {}).get("reason") or "--") if failures else "--", None),
            ("不良率", f"{fail_rate:.2f}%", None),
        ]
    )
    cols = st.columns(2)
    with cols[0]:
        _render_chart(
            _bar_chart(
                [str(row.get("reason") or "") for row in failures],
                [int(row.get("count") or 0) for row in failures],
                title="不良原因数量排行",
                color="#f59e0b",
            ),
            "不良原因数量排行条形图",
        )
    with cols[1]:
        _render_chart(
            _pie_chart(
                [str(row.get("reason") or "") for row in failures],
                [int(row.get("count") or 0) for row in failures],
                title="不良原因占比",
            ),
            "不良原因占比饼图",
        )
    _render_chart(
        _bar_chart(
            [str(row.get("device_code") or "") for row in stats.get("failure_by_device") or []],
            [int(row.get("fail_count") or 0) for row in stats.get("failure_by_device") or []],
            title="不同设备的不良数量",
            color="#fb923c",
        ),
        "不同设备不良数量条形图",
    )
    _render_table(stats.get("failure_records") or [], ["time", "device_code", "barcode", "test_item"], key="statistics_failures", filename="不良原因记录")


def render_statistics() -> None:
    """渲染生产总览及内部详情视图。"""
    try:
        options = client.dashboard_statistics_options()
        filters = _render_filters(options)
        stats = _load_snapshot(filters)
    except Exception as exc:
        st.error(f"读取统计页失败：{exc}")
        return
    view = _view()
    if view == "overview":
        _render_overview(stats)
        return
    if view not in VIEW_TITLES:
        st.session_state[VIEW_KEY] = "overview"
        st.rerun()
    _render_detail_header(view)
    renderers = {
        "production": _render_production_detail,
        "pass": _render_pass_detail,
        "fail": _render_fail_detail,
        "products": _render_products_detail,
        "devices": _render_devices_detail,
        "failures": _render_failures_detail,
    }
    renderers[view](stats)
