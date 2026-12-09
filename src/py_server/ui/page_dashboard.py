"""页面：产线测试工站监控（设备状态读取汇总表，测试数据统一读取 test_records）。"""

from __future__ import annotations

import time
from html import escape
from datetime import date, datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

from . import display
from streamlit_sortables import sort_items

from . import client
from .constants import (
    ADD_MONITOR_DEVICE_BUTTON,
    MONITOR_DEVICE_SECTION,
    MONITOR_SETTINGS_SECTION,
    PAGE_TITLE_DASHBOARD,
    SELECT_DEVICE_LABEL,
    SELECT_PROCESS_LABEL,
    SELECT_PROCESS_PLACEHOLDER,
    SAVE_MONITOR_DEVICES_BUTTON,
    STEP_FILTER_LABEL,
)

DEFAULT_COLS = 6
status_refresh_interval = "1s"
step_refresh_interval = "5s"
DASHBOARD_VIEW_TABS = "dashboard_view_tabs"
DASHBOARD_CARD_VIEWS = ("监控", "统计", "失败详情", "设备控制")
DASHBOARD_CARD_DEFAULT_VIEW = DASHBOARD_CARD_VIEWS[0]
DASHBOARD_CARD_HEIGHT = 340
DASHBOARD_BARCODE_ROWS = 4

STATUS_LABELS = {
    "空闲": "空闲",
    "测试中": "测试中",
    "通过": "通过",
    "失败": "失败",
    "禁用": "禁用",
    "离线": "离线",
}
STATUS_COLORS = {
    "空闲": "#888888",
    "测试中": "#4287f5",
    "通过": "#28a745",
    "失败": "#dc3545",
    "禁用": "#333333",
    "离线": "#6c757d",
}
STATUS_NO_CHART = {"禁用"}
METRIC_ITEMS = ["测试总数", "一次通过", "复测通过", "失败"]
FIELD_MAP = {
    "测试总数": "total",
    "一次通过": "first_pass",
    "复测通过": "retest_pass",
    "失败": "fail",
}

MON_DEL_CLICK = "mon_device_delete_click"
MON_DEL_PENDING = "mon_device_delete_pending"


def _rerun_dashboard_app() -> None:
    """切换卡片视图时整页重绘，清理已移除控件的残留节点。"""
    st.rerun(scope="app")


def _request_mon_delete() -> None:
    """执行 request_mon_delete。"""
    click = st.session_state.get(MON_DEL_CLICK)
    if click is None:
        return
    row = int(click["row"])
    ids = st.session_state.get("_mon_config_ids", [])
    if 0 <= row < len(ids):
        st.session_state[MON_DEL_PENDING] = ids[row]


def _clear_mon_delete() -> None:
    """执行 clear_mon_delete。"""
    st.session_state.pop(MON_DEL_PENDING, None)


@st.dialog(
    "确认移除监控设备", icon=":material/delete_forever:", on_dismiss=_clear_mon_delete
)
def _confirm_mon_delete(dev: dict) -> None:
    """执行 confirm_mon_delete。"""
    st.write(f"确定从监控中移除 **{dev['name']} ({dev['device_id']})** 吗？")
    st.caption("仅从监控列表移除，不会删除设备注册页中的设备。")
    with st.container(horizontal=True, horizontal_alignment="left"):
        if st.button("取消", key="cancel_mon_del"):
            _clear_mon_delete()
            st.rerun()
        if st.button("确认移除", type="primary", key="confirm_mon_del"):
            current = client.dashboard_devices()
            new_list = [d for d in current if d["device_id"] != dev["device_id"]]
            _save_config_devices(new_list)
            _clear_mon_delete()
            st.toast("已移除")
            st.rerun()


COMPACT_CSS = """
<style>
  /* 条码输入框：通过 key 生成的 .st-key-* 类定位（skill: 不用 data-testid 私有类） */
  [class*='st-key-barcode_'] input {
      font-size:20px !important; font-weight:bold !important; color:#1a73e8 !important;
      height:32px !important; padding:2px 8px !important;
  }
  [class*='st-key-barcode_'] { margin-bottom:0 !important; }
  .product-card { margin:0; padding:0; border:0; }
  .product-header { display:grid; grid-template-columns:minmax(0,1fr) auto minmax(0,1fr); align-items:center; gap:2px; min-height:16px; margin-bottom:2px; white-space:nowrap; }
  .product-label { overflow:hidden; text-overflow:ellipsis; font-size:11px; font-weight:700; }
  .product-status { justify-self:center; padding:1px 5px; border-radius:3px; font-size:9px; font-weight:600; line-height:14px; text-align:center; }
  .product-duration { justify-self:end; color:#667085; font-size:8px; line-height:14px; text-align:right; }
  .barcode-grid { display:grid; grid-template-rows:repeat(4, 52px); grid-auto-flow:row; gap:4px; align-content:start; }
  .barcode-item { display:flex; min-width:0; box-sizing:border-box; flex-direction:column; justify-content:center; padding:3px; border:1px solid #d5d9df; border-radius:6px; background:#ffffff; }
  .product-barcode { display:flex; min-width:0; width:100%; box-sizing:border-box; align-items:center; justify-content:center; overflow:hidden; background:#e5e7eb; color:#111827; padding:2px 8px; border-radius:5px; font-size:16px; font-weight:800; line-height:1.2; text-align:center; }
  [class*='st-key-dashboard_flow_card_'] { padding:0.4rem !important; gap:4px !important; }
  [class*='st-key-dashboard_device_page']:fullscreen {
      width:100vw !important; height:100vh !important; box-sizing:border-box; overflow:auto;
      padding:12px !important; background:var(--background-color, #ffffff) !important;
      color:var(--text-color, #111827) !important;
  }
  [class*='st-key-dashboard_device_page']:fullscreen::backdrop { background:#ffffff !important; }
  .dashboard-page-toolbar { display:flex; align-items:center; justify-content:flex-end; gap:6px; width:100%; }
  .dashboard-page-fullscreen-btn { padding:2px 7px; border:1px solid #dcdfe3; border-radius:4px; background:#ffffff; color:#374151; font-size:11px; line-height:18px; cursor:pointer; }
  .dashboard-page-fullscreen-hint { min-height:0; margin-top:1px; color:#dc3545; font-size:9px; text-align:right; }
  [class*='st-key-dashboard_flow_card_'] [class*='st-key-device_enabled_'] { display:none !important; }
  [class*='st-key-dashboard_flow_card_']:has([role='radiogroup'] button:nth-child(4)[aria-checked='true']) [class*='st-key-device_enabled_'] { display:block !important; }
  [class*='st-key-dashboard_card_view_'] button { min-height:29px !important; height:29px !important; padding:0 1px !important; }
  [class*='st-key-dashboard_card_view_'] button p { margin:0 !important; font-size:11px !important; line-height:1 !important; }
  .sortable-component { background:transparent !important; }
  .sortable-item {
      background:#f0f2f6 !important; color:#000 !important; border-radius:6px !important;
      padding:4px 10px !important; font-weight:700 !important; font-size:13px !important; margin:2px !important;
  }
</style>
"""


def _load_config_devices() -> list[dict]:
    """通过 FastAPI 读取看板监控设备配置。"""
    try:
        return list(client.dashboard_devices())
    except client.ApiError as exc:
        st.error(f"读取设备配置失败：{exc}")
        return []


def _save_config_devices(devices: list[dict]) -> None:
    """执行 save_config_devices。"""
    try:
        client.save_dashboard_devices(devices)
    except client.ApiError as exc:
        st.error(f"保存设备配置失败：{exc}")


def _set_device_enabled(device_id: str) -> None:
    """更新设备开启状态，保留其他配置项。"""
    enabled = bool(st.session_state.get(f"device_enabled_{device_id}", False))
    try:
        client.set_dashboard_device_enabled(device_id, enabled)
    except client.ApiError as exc:
        st.error(f"保存设备开启状态失败：{exc}")


def _registered_devices() -> list[dict]:
    """设备注册页的 devices 表（供"新增"下拉选择）。"""
    from . import client

    try:
        return [d for d in client.master_list("devices") if d.get("enabled")]
    except Exception:
        return []


def _step_names() -> dict:
    """执行 step_names。"""
    from . import client

    try:
        return {
            str(d["step_no"]): d.get("step_name") or str(d["step_no"])
            for d in client.master_list("steps")
        }
    except Exception:
        return {}


def _process_options() -> dict[str, str]:
    """按工艺配置返回工艺 label 到工艺号的映射。"""
    from . import client

    try:
        snapshot = client.master_snapshot()[0] or {}
    except Exception:
        return {}
    options: dict[str, str] = {}
    for process in snapshot.get("processes", []) or []:
        if not process.get("enabled", True):
            continue
        code = str(process.get("process_code") or "")
        if not code:
            continue
        name = str(process.get("process_name") or code)
        options[f"{code} - {name}"] = code
    return dict(sorted(options.items()))


def _process_step_map(process_code: str) -> list[tuple[str, str]]:
    """返回指定工艺的工序列表：(工序号, 工序名)。"""
    from . import client

    try:
        snapshot = client.master_snapshot()[0] or {}
    except Exception:
        return []
    step_names = {
        str(step.get("step_no")): str(
            step.get("step_name") or step.get("step_no") or ""
        )
        for step in snapshot.get("steps", [])
    }
    steps: list[tuple[str, str]] = []
    seen: set[str] = set()
    for route in snapshot.get("process_routes", []) or []:
        if str(route.get("process_code") or "") != process_code:
            continue
        step_no = str(route.get("step_no") or "")
        if not step_no or step_no in {"END", "LOCK"} or step_no in seen:
            continue
        seen.add(step_no)
        steps.append((step_no, step_names.get(step_no, step_no)))
    return steps


def _split_csv(value: object) -> list[str]:
    """拆分工艺资源中的逗号分隔字段。"""
    return [part.strip() for part in str(value or "").split(",") if part.strip()]


def _process_device_step_map(process_code: str) -> dict[str, tuple[str, str]]:
    """按工艺资源配置返回设备编号到 (工序号, 工序名) 的映射。"""
    from . import client

    try:
        snapshot = client.master_snapshot()[0] or {}
    except Exception:
        return {}
    step_names = {
        str(step.get("step_no")): str(
            step.get("step_name") or step.get("step_no") or ""
        )
        for step in snapshot.get("steps", [])
    }
    devices = {
        str(device.get("device_id")): str(device.get("device_model") or "")
        for device in snapshot.get("devices", []) or []
    }
    result: dict[str, tuple[str, str]] = {}
    for resource in snapshot.get("process_step_resources", []) or []:
        if str(resource.get("process_code") or "") != process_code:
            continue
        step_no = str(resource.get("step_no") or "")
        if not step_no or step_no in {"END", "LOCK"}:
            continue
        models = set(_split_csv(resource.get("device_models")))
        if not models:
            continue
        step_name = step_names.get(step_no, step_no)
        for device_id, model in devices.items():
            if model in models:
                result[device_id] = (step_no, step_name)
    return result


def _read_summary(device_id: str) -> dict | None:
    """通过 HTTP 读取单设备汇总。"""
    try:
        return client.station_summary(device_id)
    except Exception as exc:
        st.error(f"读取看板汇总失败：{exc}")
        st.stop()


def _read_display_status(device_id: str) -> dict:
    """通过 HTTP 读取卡片显示状态。"""
    try:
        return client.device_status(device_id)
    except Exception as exc:
        st.error(f"读取设备状态失败：{exc}")
        return {"status": "离线", "elapsed": None, "show_timer": False}


def _read_station_barcode_cards(
    device_id: str, fallback_barcode: str = ""
) -> list[dict]:
    """读取设备当前载具内的条码卡片；接口失败时保留单条码兜底。"""
    try:
        return client.station_barcode_cards(device_id)
    except Exception:
        return [{"barcode": str(fallback_barcode or "None")}]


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


def _page_fullscreen_html() -> str:
    """生成设备页整页全屏按钮。"""
    script = """
    <script>
    (() => {
      const btn = document.getElementById('dashboard-page-fullscreen-btn');
      if (!btn || btn.dataset.bound === '1') return;
      btn.dataset.bound = '1';
      btn.onclick = async () => {
        const page = btn.closest('[class*=st-key-dashboard_device_page]');
        const hint = btn.parentElement.nextElementSibling;
        try {
          if (!page) throw new Error('page not found');
          page.onfullscreenchange = () => {
            btn.textContent = document.fullscreenElement === page ? '⛶ 退出全屏' : '⛶ 全屏';
          };
          if (document.fullscreenElement) await document.exitFullscreen();
          else if (page.requestFullscreen) await page.requestFullscreen();
          else throw new Error('fullscreen unsupported');
          hint.textContent = '';
        } catch (err) {
          hint.textContent = '当前浏览器阻止了全屏，请检查浏览器权限';
        }
      };
    })();
    </script>
    """
    return (
        '<div class="dashboard-page-toolbar">'
        '<button type="button" id="dashboard-page-fullscreen-btn" class="dashboard-page-fullscreen-btn">⛶ 全屏</button>'
        '</div>'
        '<div class="dashboard-page-fullscreen-hint"></div>'
        f'{script}'
    )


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


@st.fragment(run_every=status_refresh_interval)
def _render_card_status_fragment(
    device_id: str,
    container,
    name: str,
    barcode: str,
    barcode_cards: list[dict] | None = None,
    barcode_columns: int = 1,
) -> None:
    """只刷新设备状态、计时和载具内条码卡片。"""
    status_info = _read_display_status(device_id)
    display_status = str(status_info.get("status") or "离线")
    elapsed = status_info.get("elapsed")
    show_time = elapsed is not None and bool(status_info.get("show_timer"))
    current_cards = _read_station_barcode_cards(device_id, barcode)
    with container:
        st.html(
            _product_card_html(
                name,
                current_cards or barcode_cards,
                barcode,
                display_status,
                int(elapsed) if show_time else 0,
                show_time,
                barcode_columns,
            )
        )


@st.fragment(run_every=step_refresh_interval)
def _render_chart_watch_fragment(
    device_id: str, applied_range, barcode_cards: list[dict] | None = None
) -> None:
    """只检测统计/状态签名；变化时触发一次完整重绘，不每秒重建卡片。"""
    chart_key = f"chart_sig_{device_id}"
    status_info = _read_display_status(device_id)
    stats = _device_stats(device_id, applied_range)
    signature = _card_stats_signature(stats, status_info, barcode_cards)
    if st.session_state.get(chart_key) != signature:
        st.session_state[chart_key] = signature
        st.rerun()


@st.fragment
def _render_one_card_fragment(device: dict) -> None:
    """每张卡片独立 fragment：toggle 只重绘当前卡片，不影响其他卡片。"""
    data = _read_summary(device["device_id"]) or {}
    applied = _effective_stat_range()
    data = {**data, **_device_stats(device["device_id"], applied)}
    fallback_barcode = str(data.get("barcode") or "")
    data["barcode_cards"] = _read_station_barcode_cards(
        device["device_id"], fallback_barcode
    )
    _render_card(device, data)
    _render_chart_watch_fragment(device["device_id"], applied, data["barcode_cards"])


def _render_card(device: dict, data: dict | None) -> str:
    """渲染卡片内容，并在底部提供独立视图切换。"""
    data = data or {}
    name = device.get("name") or device.get("device_id")
    device_id = device.get("device_id", "")
    view_key = f"dashboard_card_view_{device_id}"
    barcode_cards = list(data.get("barcode_cards") or [])
    flow_columns = int(st.session_state.get("mon_cols", DEFAULT_COLS))
    barcode_columns = _barcode_columns_for_flow_columns(flow_columns)
    # 四种视图保持同一固定高度，内容超出时在卡片内部滚动。
    with st.container(
        border=True,
        height=DASHBOARD_CARD_HEIGHT,
        key=f"dashboard_flow_card_{device_id}",
    ):
        st.markdown(f"##### {name}", text_alignment="center")
        selected_view = st.segmented_control(
            "卡片视图",
            options=list(DASHBOARD_CARD_VIEWS),
            default=DASHBOARD_CARD_DEFAULT_VIEW,
            key=view_key,
            label_visibility="collapsed",
            width="content",
            wrap=False,
            on_change=_rerun_dashboard_app,
        )
        selected_view = str(selected_view or DASHBOARD_CARD_DEFAULT_VIEW)
        status_info = _read_display_status(device_id)
        display_status = str(status_info.get("status") or "离线")
        barcode = (
            "None"
            if display_status in {"空闲", "离线", "禁用"} or not data.get("barcode")
            else str(data["barcode"])
        )
        content = st.empty()
        with content.container():
            if selected_view == "监控":
                status_container = st.container()
                _render_card_status_fragment(
                    device_id,
                    status_container,
                    name,
                    barcode,
                    barcode_cards,
                    barcode_columns,
                )
            elif selected_view == "统计":
                chart_key = f"chart_sig_{device_id}"
                signature = _card_stats_signature(data, status_info, barcode_cards)
                if st.session_state.get(chart_key) != signature:
                    st.session_state[chart_key] = signature
                # 即使签名未变化也必须渲染，否则无数据/重绘后图表和文字会消失。
                st.plotly_chart(
                    _chart(data),
                    width="stretch",
                    config={"displayModeBar": False},
                    alt=f"{name} 测试数据统计条形图",
                    key=f"chart_{device_id}",
                )
            elif selected_view == "失败详情":
                details = client.station_fail_details(device_id)
                if details:
                    frame = pd.DataFrame(
                        [
                            {"工件条码": d["barcode"], "失败信息": d["test_item"]}
                            for d in details
                        ]
                    )
                    display.dataframe(
                        frame,
                        hide_index=True,
                        width="stretch",
                        alt=f"{name} 失败项明细列表",
                    )
                else:
                    st.caption("暂无失败记录")
            elif selected_view == "设备控制":
                enabled = bool(device.get("enable", True))
                toggle_key = f"device_enabled_{device_id}"
                if toggle_key not in st.session_state:
                    st.session_state[toggle_key] = enabled
                with st.container(horizontal=True, vertical_alignment="center"):
                    st.markdown("设备开启")
                    st.toggle(
                        "设备开启",
                        key=toggle_key,
                        label_visibility="collapsed",
                        on_change=_set_device_enabled,
                        args=(device_id,),
                    )
    return selected_view


def _render_device_manager(config_devices: list[dict]) -> list[dict]:
    """监控设备管理（新增/编辑/删除），默认折叠容器。"""
    all_config = list(config_devices)

    with st.expander(MONITOR_SETTINGS_SECTION, expanded=False):
        step_names = _step_names()

        st.subheader(MONITOR_DEVICE_SECTION)

        # 新增：按工艺配置决定设备归属工序
        registered = _registered_devices()
        shown_ids = [x["device_id"] for x in all_config]
        candidates = [d for d in registered if d["device_id"] not in shown_ids]

        if candidates:
            process_options = _process_options()
            selected_process_label = st.selectbox(
                SELECT_PROCESS_LABEL,
                list(process_options),
                index=None,
                placeholder=SELECT_PROCESS_PLACEHOLDER,
                key="mon_process_select",
                persist_state="session",
                on_change="rerun",
            )
            selected_process_code = process_options.get(selected_process_label or "")
            process_device_steps = (
                _process_device_step_map(selected_process_code)
                if selected_process_code
                else {}
            )
            process_steps = (
                _process_step_map(selected_process_code)
                if selected_process_code
                else []
            )
            step_filter_options = ["全部"] + [
                f"{step_no} - {step_name}" for step_no, step_name in process_steps
            ]
            selected_step_filter = st.selectbox(
                STEP_FILTER_LABEL,
                step_filter_options,
                key="mon_filter_step",
                persist_state="session",
                on_change="rerun",
                disabled=not selected_process_code,
            )
            filtered_device_ids = {
                device_id
                for device_id, (step_no, _) in process_device_steps.items()
                if selected_step_filter == "全部"
                or selected_step_filter.startswith(f"{step_no} - ")
            }
            filtered = [d for d in candidates if d["device_id"] in filtered_device_ids]
            if filtered:
                with st.form("mon_device_create_form", clear_on_submit=False):
                    picked = st.selectbox(
                        SELECT_DEVICE_LABEL,
                        options=[d["device_id"] for d in filtered],
                        key="mon_add_select",
                    )
                    submitted = st.form_submit_button(ADD_MONITOR_DEVICE_BUTTON)
                if submitted:
                    d = next(x for x in filtered if x["device_id"] == picked)
                    step_no, step_name = process_device_steps[d["device_id"]]
                    all_config.append(
                        {
                            "device_id": d["device_id"],
                            "name": d.get("device_name") or d["device_id"],
                            "step_no": step_no,
                            "step_name": step_name,
                            "enable": True,
                        }
                    )
                    _save_config_devices(all_config)
                    st.toast(f"已添加 {d['device_id']}")
                    st.rerun()
            else:
                st.info("当前筛选条件下没有可添加的设备。")
        else:
            st.info("设备注册页中没有可添加的启用设备。")

        # 列表（data_editor + 删除列）
        st.session_state["_mon_config_ids"] = [d["device_id"] for d in all_config]
        frame = pd.DataFrame(
            [
                {
                    "设备编号": d["device_id"],
                    "设备名称": d["name"],
                    "所属工序": (
                        d.get("step_name")
                        or (f"工序{d['step_no']}" if d.get("step_no") else "")
                    ),
                    "删除": "删除",
                }
                for d in all_config
            ]
        )
        edited = None
        if all_config:
            edited = display.data_editor(
                frame,
                column_config={
                    "设备编号": st.column_config.TextColumn(
                        "设备编号", disabled=True, width="medium"
                    ),
                    "设备名称": st.column_config.TextColumn(
                        "设备名称", required=True, width="medium"
                    ),
                    "所属工序": st.column_config.TextColumn(
                        "所属工序", disabled=True, width="medium"
                    ),
                    "删除": st.column_config.ButtonColumn(
                        "删除",
                        type="tertiary",
                        on_click=_request_mon_delete,
                        key=MON_DEL_CLICK,
                        width="small",
                    ),
                },
                hide_index=True,
                num_rows="fixed",
                width="stretch",
                alt="监控设备列表",
            )
        else:
            st.info("暂无监控设备，请在上方新增")

        if st.button(
            SAVE_MONITOR_DEVICES_BUTTON, icon=":material/save:", key="mon_save_names"
        ):
            if edited is not None:
                name_map = dict(zip(edited["设备编号"], edited["设备名称"]))
                new_list = []
                for d in all_config:
                    nd = dict(d)
                    if nd["device_id"] in name_map:
                        nd["name"] = name_map[nd["device_id"]]
                    new_list.append(nd)
                _save_config_devices(new_list)
                st.toast("监控设备已保存")
                st.rerun()

        pending = st.session_state.get(MON_DEL_PENDING)
        if pending:
            dev = next((d for d in all_config if d["device_id"] == pending), None)
            if dev is None:
                _clear_mon_delete()
            else:
                _confirm_mon_delete(dev)

        _render_display_order(all_config)

    return all_config


DT_FORMAT = "%Y/%m/%d %H:%M:%S."


def _fmt_time(value: datetime) -> str:
    """输出统一时间字符串。"""
    return value.strftime(DT_FORMAT) + f"{value.microsecond // 1000:03d}"


def _parse_stat_time(value) -> datetime | None:
    """解析统计时间；支持 datetime/date、YYYY-MM-DD HH:MM:SS 及报告里的斜杠格式。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    value = str(value).strip()
    if not value:
        return None
    for fmt in (
        "%Y/%m/%d %H:%M:%S.%f",
        "%Y/%m/%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S.%f",
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%Y-%m-%d %H:%M",
    ):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def _effective_stat_range():
    """设备页和工序页固定统计当天。"""
    end = datetime.now()
    return end.replace(hour=0, minute=0, second=0, microsecond=0), end


def _stats_for_range(
    device_id: str,
    start: datetime | None,
    end: datetime | None,
    step_no: str | None = None,
) -> dict:
    """按生效时间区间，从统一测试报告库 report_index 统计该设备的数据。"""
    records: list[dict] = []
    rows = client.report_index(None, step_no)
    for row in rows:
        if str(row.get("station") or "") == str(device_id):
            pass
        elif step_no and str(row.get("step_no") or "") == str(step_no):
            pass
        else:
            continue
        ts = _parse_stat_time(str(row.get("testexecutetime") or ""))
        if ts is None:
            continue
        if start is not None and ts < start:
            continue
        if end is not None and ts > end:
            continue
        records.append(
            {
                "barcode": str(row.get("barcode") or ""),
                "ts": ts,
                "failed": bool(str(row.get("failed_step") or "").strip()),
            }
        )

    total = len(records)
    fail = sum(1 for r in records if r["failed"])
    # 复测判定：同一条码在该设备内按时间排序，第一条 PASS 记一次通过，后续记复测通过
    by_barcode: dict[str, list[dict]] = {}
    for r in records:
        by_barcode.setdefault(r["barcode"], []).append(r)
    first_pass = 0
    retest_pass = 0
    for group in by_barcode.values():
        passes = [r for r in sorted(group, key=lambda x: x["ts"]) if not r["failed"]]
        if passes:
            first_pass += 1
            retest_pass += len(passes) - 1
    return {
        "total": total,
        "first_pass": first_pass,
        "retest_pass": retest_pass,
        "fail": fail,
    }


def _device_stats(device_id: str, applied) -> dict:
    """卡片测试数据统一来自统一库 test_records；时间区间为空时统计当天。"""
    keys = ("total", "first_pass", "retest_pass", "fail")
    start, end = applied
    if end is None:
        end = datetime.now()
    return {k: int(_stats_for_range(device_id, start, end).get(k) or 0) for k in keys}


def _range_caption() -> str:
    """显示设备页/工序页的固定当天统计区间。"""
    a, _ = _effective_stat_range()
    return f"统计区间：{_fmt_time(a)} ~ now"


def _render_display_order(all_config: list[dict]) -> None:
    """显示设置：每行卡片数和拖拽顺序。"""
    st.markdown("**显示设置**")
    st.number_input(
        "每行卡片数",
        min_value=1,
        max_value=12,
        value=DEFAULT_COLS,
        step=1,
        key="mon_cols",
    )
    if all_config:
        st.caption("拖拽下面的设备卡片调节显示顺序（从左到右、从上到下）。")
        labels = [f"{d['name']} ({d['device_id']})" for d in all_config]
        sorted_labels = sort_items(
            labels,
            direction="horizontal",
            key="dashboard_device_order_sort",
        )
        label_to_dev = {f"{d['name']} ({d['device_id']})": d for d in all_config}
        new_list = [label_to_dev[x] for x in sorted_labels if x in label_to_dev]
        if new_list and len(new_list) == len(all_config) and new_list != all_config:
            _save_config_devices(new_list)
    else:
        st.info("当前没有显示的设备，请先在“监控设备列表”中新增")


def _render_cards_fragment() -> None:
    """只负责静态卡片布局；状态条和图表变化由独立 fragment 局部刷新。"""
    devices = _load_config_devices()
    n_cols = max(1, int(st.session_state.get("mon_cols", DEFAULT_COLS)))
    if not devices:
        st.info("当前没有显示的设备，请在“监控设备列表”中新增")
        return
    rows = [devices[i : i + n_cols] for i in range(0, len(devices), n_cols)]
    for row in rows:
        row_cols = st.columns(n_cols, gap="small")
        for idx, col in enumerate(row_cols):
            if idx < len(row):
                with col:
                    _render_one_card_fragment(row[idx])


@st.fragment(run_every=step_refresh_interval)
def _render_step_fragment() -> None:
    """工序页：按工序聚合监控设备列表中的统计数据。"""
    devices = _load_config_devices()
    if not devices:
        st.info("当前没有显示的设备，请先在“监控设备列表”中新增")
        return

    applied = _effective_stat_range()
    st.caption(_range_caption())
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


def _render_statistics_page() -> None:
    """设备页第三页签：产线产量与良率统计。"""
    today = date.today()
    try:
        options = client.dashboard_statistics_options()
    except Exception as exc:
        st.error(f"读取统计筛选项失败：{exc}")
        return

    st.markdown("**产线：** 当前产线")
    filter_cols = st.columns(4)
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
    selected_process = filter_cols[0].selectbox(
        "工艺", ["全部"] + process_codes, key="dashboard_statistics_process"
    )
    selected_component = filter_cols[1].selectbox(
        "组件号", ["全部"] + component_codes, key="dashboard_statistics_component"
    )
    selected_step_label = filter_cols[2].selectbox(
        "工序", ["全部"] + list(step_options), key="dashboard_statistics_step"
    )
    selected_device_label = filter_cols[3].selectbox(
        "设备", ["全部"] + list(device_options), key="dashboard_statistics_device"
    )

    st.markdown("**月份图时间范围**")
    year_options = sorted(set((options.get("years") or []) + [today.year]), reverse=True)
    default_start_year = min(year_options) if year_options else today.year
    default_end_year = max(year_options) if year_options else today.year
    year_cols = st.columns(2)
    monthly_start_year = int(year_cols[0].selectbox(
        "开始年份", year_options, index=year_options.index(default_start_year),
        key="dashboard_statistics_month_start",
    ))
    monthly_end_year = int(year_cols[1].selectbox(
        "结束年份", year_options, index=year_options.index(default_end_year),
        key="dashboard_statistics_month_end",
    ))
    st.markdown("**日图时间范围**")
    selected_daily_range = st.date_input(
        "日图日期",
        value=(today - timedelta(days=8), today),
        format="YYYY-MM-DD",
        key="dashboard_statistics_daily_range",
        required=True,
        label_visibility="collapsed",
    )
    if isinstance(selected_daily_range, tuple):
        daily_start_date, daily_end_date = selected_daily_range
    else:
        daily_start_date = daily_end_date = selected_daily_range
    st.markdown("**小时图日期**")
    hourly_date = st.date_input(
        "小时图日期",
        value=today,
        format="YYYY-MM-DD",
        key="dashboard_statistics_hourly_date",
        required=True,
        label_visibility="collapsed",
    )
    try:
        stats = client.dashboard_statistics(
            monthly_start_year=monthly_start_year,
            monthly_end_year=monthly_end_year,
            daily_start_date=daily_start_date.isoformat(),
            daily_end_date=daily_end_date.isoformat(),
            hourly_date=hourly_date.isoformat(),
            process_code=None if selected_process == "全部" else selected_process,
            component_code=None if selected_component == "全部" else selected_component,
            step_no=None if selected_step_label == "全部" else step_options[selected_step_label],
            device_code=device_options.get(selected_device_label) or None,
        )
    except Exception as exc:
        st.error(f"读取统计页失败：{exc}")
        return

    kpis = stats.get("kpis") or {}
    cumulative = kpis.get("cumulative") or {}
    month = kpis.get("month") or {}
    today_stats = kpis.get("today") or {}
    kpi_cols = st.columns(5)
    kpi_cols[0].metric("累计产量", f"{int(cumulative.get('production') or 0):,}")
    kpi_cols[1].metric("累计良率", f"{float(cumulative.get('yield_rate') or 0):.2f}%")
    kpi_cols[2].metric("本月产量", f"{int(month.get('production') or 0):,}")
    kpi_cols[3].metric("本月良率", f"{float(month.get('yield_rate') or 0):.2f}%")
    kpi_cols[4].metric(
        "今日产量 / 良率",
        f"{int(today_stats.get('production') or 0):,} / {float(today_stats.get('yield_rate') or 0):.2f}%",
    )

    target_yield = float(stats.get("target_yield") or 98.0)
    st.plotly_chart(
        _trend_chart(stats.get("monthly") or [], "每月产量 & 良率"),
        width="stretch",
        config={"displayModeBar": False},
        alt="每月产量与良率双轴图",
    )
    st.plotly_chart(
        _trend_chart(
            stats.get("daily") or [],
            "每日产量 & 良率",
            target_yield=target_yield,
        ),
        width="stretch",
        config={"displayModeBar": False},
        alt="每日产量与良率双轴图",
    )
    st.plotly_chart(
        _trend_chart(stats.get("hourly") or [], "选中区间每小时产量 & 良率"),
        width="stretch",
        config={"displayModeBar": False},
        alt="选中区间每小时产量与良率双轴图",
    )

    rows = []
    for item in stats.get("devices") or []:
        range_metrics = item.get("range") or {}
        today_metrics = item.get("today") or {}
        month_metrics = item.get("month") or {}
        cumulative_metrics = item.get("cumulative") or {}
        rows.append(
            {
                "设备": item.get("device_name") or item.get("device_code") or "",
                "区间产量": int(range_metrics.get("production") or 0),
                "区间良率": f"{float(range_metrics.get('yield_rate') or 0):.2f}%",
                "今日产量": int(today_metrics.get("production") or 0),
                "今日良率": f"{float(today_metrics.get('yield_rate') or 0):.2f}%",
                "本月产量": int(month_metrics.get("production") or 0),
                "本月良率": f"{float(month_metrics.get('yield_rate') or 0):.2f}%",
                "累计产量": int(cumulative_metrics.get("production") or 0),
                "累计良率": f"{float(cumulative_metrics.get('yield_rate') or 0):.2f}%",
            }
        )
    st.markdown("**设备明细表**")
    display.dataframe(
        pd.DataFrame(rows),
        hide_index=True,
        width="stretch",
        alt="设备产量与良率明细表",
    )


def render() -> None:
    """执行 render。"""
    st.markdown(COMPACT_CSS, unsafe_allow_html=True)
    st.title(PAGE_TITLE_DASHBOARD)

    # 合并后的监控设备与显示设置，不在 fragment 内，避免刷新打断
    devices = _load_config_devices()
    _render_device_manager(devices)

    # 监控内容用 tab 组织：设备页 / 工序页 / 统计页
    with st.container(border=True, key="dashboard_device_page"):
        tab_device, tab_step, tab_statistics = st.tabs(
            ["设备页", "工序页", "统计页"],
            key=DASHBOARD_VIEW_TABS,
            on_change="rerun",
        )
        # 只渲染当前选中的页签：未选中页签不注册刷新 fragment。
        if tab_device.open:
            with tab_device:
                st.html(_page_fullscreen_html(), unsafe_allow_javascript=True)
                _render_cards_fragment()
        elif tab_step.open:
            with tab_step:
                _render_step_fragment()
        elif tab_statistics.open:
            with tab_statistics:
                _render_statistics_page()
