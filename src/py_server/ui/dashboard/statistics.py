"""工序页与统计页。"""

from __future__ import annotations

import plotly.graph_objects as go
import pandas as pd
import streamlit as st
from .. import display, client
from datetime import date, timedelta
from .constants import step_refresh_interval
from .data import _device_stats, _effective_stat_range, _load_config_devices
from .components import _trend_chart


@st.fragment(run_every=step_refresh_interval)
def _render_step_fragment() -> None:
    """工序页：按工序聚合监控设备列表中的统计数据。"""
    devices = _load_config_devices()
    if not devices:
        st.info("当前没有显示的设备，请先在“监控设备列表”中新增")
        return

    applied = _effective_stat_range()
    groups: dict[str, dict] = {}
    for d in devices:
        step_no = str(d.get("step_no") or "")
        step_name = str(d.get("step_name") or f"工序{step_no}")
        if step_no not in groups:
            groups[step_no] = {
                "step_name": step_name,
                "device_count": 0,
                "total": 0,
                "first_pass": 0,
                "retest_pass": 0,
                "fail": 0,
            }
        g = groups[step_no]
        g["device_count"] += 1

        stats = _device_stats(d["device_id"], applied)
        for k in ("total", "first_pass", "retest_pass", "fail"):
            g[k] += int(stats.get(k) or 0)

    rows = []
    for step_no in sorted(
        groups, key=lambda x: (not x.isdigit(), int(x) if x.isdigit() else x)
    ):
        g = groups[step_no]
        total = g["total"]
        pass_cnt = g["first_pass"] + g["retest_pass"]
        rows.append(
            {
                "工序号": step_no,
                "工序名": g["step_name"],
                "监控设备数": g["device_count"],
                "测试总数": total,
                "一次通过": g["first_pass"],
                "复测通过": g["retest_pass"],
                "失败": g["fail"],
                "合格率": f"{(pass_cnt / total * 100):.1f}%" if total else "--",
            }
        )
    frame = pd.DataFrame(rows)
    display.dataframe(
        frame, hide_index=True, width="stretch", alt="按工序划分的监控设备统计汇总"
    )

    if frame.empty:
        return
    fig = go.Figure()
    for col, name, color in (
        ("测试总数", "测试总数", "#6c757d"),
        ("一次通过", "一次通过", "#28a745"),
        ("复测通过", "复测通过", "#4287f5"),
        ("失败", "失败", "#dc3545"),
    ):
        fig.add_bar(
            x=[f"{r['工序号']} {r['工序名']}" for r in rows],
            y=[r[col] for r in rows],
            name=name,
            marker_color=color,
        )
    fig.update_layout(
        barmode="group",
        height=300,
        margin=dict(l=4, r=4, t=8, b=4),
        xaxis_title="工序",
        yaxis_title="数量",
        bargap=0.25,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.08),
    )
    st.plotly_chart(
        fig,
        width="stretch",
        config={"displayModeBar": False},
        alt="按工序划分的测试统计分组柱状图",
    )
