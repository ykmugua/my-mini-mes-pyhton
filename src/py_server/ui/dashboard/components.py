"""设备卡片、格式化与图表组件。"""

from __future__ import annotations

import plotly.graph_objects as go
import time
from .. import display
from html import escape
from plotly.subplots import make_subplots
from .constants import DEFAULT_COLS, FIELD_MAP, METRIC_ITEMS, STATUS_COLORS, STATUS_LABELS


def _fmt_hms(seconds) -> str:
    """执行 fmt_hms。"""
    s = max(0, int(seconds or 0))
    return f"{s // 3600:02d}:{(s % 3600) // 60:02d}:{s % 60:02d}"


def _status_seconds(data: dict) -> int:
    """执行 status_seconds。"""
    status = str(data.get("status") or "空闲")
    if status in ("通过", "失败"):
        return int(data.get("test_duration") or 0)
    since = data.get("status_since")
    return max(0, int(time.time()) - int(since)) if since else 0


def _status_block(status: str, seconds: int = 0, show_time: bool = True) -> str:
    """执行 status_block。"""
    label = STATUS_LABELS.get(status, "空闲")
    color = STATUS_COLORS.get(status, STATUS_COLORS["空闲"])
    t = _fmt_hms(seconds) if show_time else ""
    return (
        f'<span class="product-status" style="background-color:{color};color:#ffffff;">{label}</span>'
        + (f'<span class="product-duration">{t}</span>' if t else "")
    )


def _barcode_labels(barcode_cards: list[dict] | None, fallback: str) -> list[str]:
    """提取条码卡片展示值；无列表时保留单条码兜底。"""
    labels = [
        str(item.get("barcode") or "").strip()
        for item in (barcode_cards or [])
        if str(item.get("barcode") or "").strip()
    ]
    return labels or [str(fallback or "None")]


def _barcode_columns_for_flow_columns(flow_columns: int) -> int:
    """以每行 6 张流式卡片为基准，换算条码区可用列数。"""
    return max(1, DEFAULT_COLS // max(1, int(flow_columns)))


def _product_card_html(
    name: str,
    barcode_cards: list[dict] | None,
    fallback_barcode: str,
    status: str,
    seconds: int,
    show_time: bool,
    barcode_columns: int = 1,
) -> str:
    """按监控卡片样式输出设备状态和载具内多张条码卡片。"""
    label = STATUS_LABELS.get(status, "空闲")
    color = STATUS_COLORS.get(status, STATUS_COLORS["空闲"])
    duration = _fmt_hms(seconds) if show_time else ""
    safe_name = escape(str(name or ""))
    duration_html = (
        f'<span class="product-duration">{duration}</span>' if duration else ""
    )
    barcode_html = "".join(
        f'<div class="barcode-item">'
        f'<div class="product-header">'
        f'<span class="product-label">{safe_name}</span>'
        f'<span class="product-status" style="background-color:{color};color:#ffffff;">{label}</span>'
        f"{duration_html}"
        f"</div>"
        f'<div class="product-barcode">{escape(barcode)}</div>'
        f"</div>"
        for barcode in _barcode_labels(barcode_cards, fallback_barcode)
    )
    return (
        f'<div class="product-card">'
        f'<div class="barcode-grid" style="grid-template-columns:repeat({barcode_columns},minmax(0,1fr));">'
        f"{barcode_html}</div>"
        f"</div>"
    )


def _chart(data: dict):
    """生成设备统计横向条形图。"""
    total = int(data.get("total", 0) or 0)
    values, texts = [], []
    for item in METRIC_ITEMS:
        val = int(data.get(FIELD_MAP[item], 0) or 0)
        values.append(val)
        texts.append(
            f"{val} ({val / total * 100:.1f}%)" if total > 0 else f"{val} (--)"
        )
    fig = go.Figure(
        go.Bar(
            x=values,
            y=METRIC_ITEMS,
            orientation="h",
            marker_color=["#6c757d", "#28a745", "#4287f5", "#dc3545"],
            text=texts,
            textposition="auto",
            hovertemplate="%{y}: %{text}<extra></extra>",
        )
    )
    fig.update_layout(
        height=140,
        margin=dict(l=4, r=4, t=2, b=2),
        xaxis=dict(visible=False),
        yaxis=dict(autorange="reversed", tickfont=dict(size=10)),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        showlegend=False,
        bargap=0.3,
    )
    return fig


def _card_stats_signature(
    data: dict | None,
    display: dict | None,
    barcode_cards: list[dict] | None = None,
) -> tuple:
    """统计图重绘签名：统计值或显示状态变化时才刷新图表。"""
    data = data or {}
    status_info = display or {}
    barcode_signature = tuple(
        str(item.get("barcode") or "") for item in (barcode_cards or [])
    )
    return (
        str(status_info.get("status") or ""),
        int(data.get("total") or 0),
        int(data.get("first_pass") or 0),
        int(data.get("retest_pass") or 0),
        int(data.get("fail") or 0),
        barcode_signature,
    )


def _trend_chart(rows: list[dict], title: str, *, target_yield: float | None = None):
    """生成产量柱状图与良率折线双轴图。"""
    labels = [str(row.get("label") or "") for row in rows]
    production = [int(row.get("production") or 0) for row in rows]
    yields = [float(row.get("yield_rate") or 0) for row in rows]
    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_bar(
        x=labels,
        y=production,
        name="产量",
        marker_color="#3b82f6",
        hovertemplate="%{x}<br>产量：%{y}<extra></extra>",
        secondary_y=False,
    )
    fig.add_scatter(
        x=labels,
        y=yields,
        name="良率",
        mode="lines+markers",
        line=dict(color="#16a34a", width=2),
        hovertemplate="%{x}<br>良率：%{y:.2f}%<extra></extra>",
        secondary_y=True,
    )
    if target_yield is not None:
        fig.add_scatter(
            x=labels,
            y=[float(target_yield)] * len(labels),
            name=f"目标良率 {target_yield:.0f}%",
            mode="lines",
            line=dict(color="#f59e0b", width=1.5, dash="dash"),
            hoverinfo="skip",
            secondary_y=True,
        )
    fig.update_layout(
        title=dict(text=title, font=dict(size=14)),
        height=280,
        margin=dict(l=20, r=20, t=42, b=24),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=1.12, x=0),
        bargap=0.35,
    )
    fig.update_yaxes(title_text="产量", rangemode="tozero", secondary_y=False)
    fig.update_yaxes(title_text="良率(%)", range=[0, 100], secondary_y=True)
    return fig
