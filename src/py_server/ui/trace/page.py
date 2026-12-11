"""生产追溯：设备 → 测试单元 → 产品条码 → 检测记录。"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from .. import client, display


def _parse_time(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    for fmt in ("%Y/%m/%d %H:%M:%S.%f", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def render() -> None:
    """渲染生产追溯页面。"""
    st.title("生产追溯")
    st.caption("设备 → 测试单元 → 产品条码 → 完整检测记录")
    try:
        options = client.dashboard_statistics_options()
    except Exception as exc:
        st.error(f"读取追溯筛选项失败：{exc}")
        return
    devices = options.get("devices") or []
    device_options = {
        f"{item.get('device_name') or item['device_code']} ({item['device_code']})": item["device_code"]
        for item in devices
    }
    today = date.today()
    selected_range = st.date_input(
        "追溯日期",
        value=(today - timedelta(days=6), today),
        format="YYYY-MM-DD",
        key="trace_date_range",
    )
    if isinstance(selected_range, tuple):
        start_date, end_date = selected_range
    else:
        start_date = end_date = selected_range
    if not device_options:
        st.info("暂无设备数据")
        return
    device_label = st.selectbox("设备", list(device_options), key="trace_device")
    device_code = device_options[device_label]
    try:
        reports = client.report_query(device_code=device_code, limit=1000)
    except Exception as exc:
        st.error(f"读取设备测试记录失败：{exc}")
        return
    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date + timedelta(days=1), datetime.min.time())
    filtered = []
    for row in reports:
        ts = _parse_time(row.get("test_execute_time") or row.get("create_time"))
        if ts is not None and start_dt <= ts < end_dt:
            filtered.append({**row, "_ts": ts})
    if not filtered:
        st.info("当前设备和日期范围内暂无测试记录")
        return

    unit_values = sorted({str(row.get("unit_no") or "/") for row in filtered})
    unit = st.selectbox("测试单元 / 舱位", unit_values, key="trace_unit")
    unit_rows = [row for row in filtered if str(row.get("unit_no") or "/") == unit]
    barcodes = sorted({str(row.get("barcode") or "") for row in unit_rows if row.get("barcode")})
    if not barcodes:
        st.info("当前舱位暂无条码记录")
        return
    barcode = st.selectbox("产品条码", barcodes, key="trace_barcode")
    barcode_rows = sorted(
        [row for row in unit_rows if str(row.get("barcode") or "") == barcode],
        key=lambda row: row["_ts"],
        reverse=True,
    )

    st.markdown("### 条码检测履历")
    history = [
        {
            "检测时间": row["_ts"].strftime("%Y/%m/%d %H:%M:%S"),
            "工序": row.get("step_no") or "",
            "程序": row.get("program_name") or "",
            "版本": row.get("program_version") or "",
            "结果": row.get("result") or "",
            "失败项": "、".join(row.get("fail_test_steps") or []),
        }
        for row in barcode_rows
    ]
    display.dataframe(
        pd.DataFrame(history),
        hide_index=True,
        width="stretch",
        alt="产品条码检测履历",
        key="trace_history",
    )

    record_labels = {
        f"{row['_ts']:%Y/%m/%d %H:%M:%S} · {row.get('result') or ''} · #{row.get('record_id') or row.get('id') or ''}": row
        for row in barcode_rows
    }
    selected_label = st.selectbox("选择检测记录", list(record_labels), key="trace_record")
    selected = record_labels[selected_label]
    record_id = selected.get("record_id") or selected.get("id")
    if not record_id:
        st.info("当前记录缺少内部主键，无法读取明细")
        return
    try:
        details = client.report_details(record_id)
    except Exception as exc:
        st.error(f"读取检测明细失败：{exc}")
        return
    detail_rows = [
        {
            "测试项目": item.get("test_item") or "",
            "测试步骤": item.get("test_step") or "",
            "标准值": item.get("standard_value") or "",
            "下限": item.get("lower_value") or "",
            "上限": item.get("upper_value") or "",
            "测量值": item.get("measure_value") or "",
            "判定": item.get("test_result") or "",
            "开始时间": item.get("test_begin_time") or "",
            "结束时间": item.get("test_end_time") or "",
        }
        for item in details
    ]
    st.markdown("### 完整检测记录")
    display.dataframe(
        pd.DataFrame(detail_rows),
        hide_index=True,
        width="stretch",
        alt="产品条码完整检测记录",
        key="trace_details",
    )
