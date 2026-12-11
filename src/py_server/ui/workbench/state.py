"""工位操作台常量和 Session State 辅助。"""

from __future__ import annotations

import streamlit as st
from typing import Any


INBOUND_TRAY_KEY = "workbench_inbound_active_tray"


INBOUND_CAPACITY_KEY = "workbench_inbound_capacity"


INBOUND_ERROR_KEY = "workbench_inbound_error"


INBOUND_TOKEN_KEY = "workbench_inbound_token"


INBOUND_SUBMITTED_KEY = "workbench_inbound_submitted"


INBOUND_MESSAGE_KEY = "workbench_inbound_message"


INBOUND_FOCUS_KEY = "workbench_inbound_focus_key"


INBOUND_STEP_KEY = "workbench_process_step"


INBOUND_STEP_NO_KEY = "workbench_inbound_step_no"


INBOUND_PROCESS_KEY = "workbench_inbound_process"


TRAY_INPUT_KEY = "workbench_inbound_tray_input"


BARCODE_COLUMNS_KEY = "workbench_barcode_columns"


UNLOCK_ERROR_KEY = "workbench_unlock_error"


UNLOCK_TOKEN_KEY = "workbench_unlock_token"


UNBIND_SCAN_KEY = "workbench_unbind_scan"


UNBIND_TOKEN_KEY = "workbench_unbind_token"


UNBIND_PENDING_KEY = "workbench_unbind_pending"


WIP_DOWNLINE_CLICK_KEY = "wip_downline_click"


WIP_DOWNLINE_BARCODES_KEY = "wip_downline_barcodes"


WIP_DOWNLINE_PENDING_KEY = "wip_downline_pending_barcode"


def _text(value: Any) -> str:
    """执行 text。"""
    if value is None:
        return ""
    text = str(value).strip()
    return "" if text.lower() in {"nan", "none"} else text


def _focus_scan_input(
    scan_key: str,
    marker: str,
    *,
    select_existing: bool = False,
) -> None:
    """Focus a scanner field once after an explicit scan-flow transition."""
    st.html(
        f"""
        <div data-scan-focus-marker="{marker}"></div>
        <script>
        (() => {{
          const marker = "{marker}";
          let attempts = 0;
          const timer = setInterval(() => {{
            attempts += 1;
            const root = document.querySelector('.st-key-{scan_key}');
            const input = root?.querySelector('input');
            if (input && !input.disabled) {{
              input.focus({{ preventScroll: true }});
              if ({str(select_existing).lower()}) input.select();
              clearInterval(timer);
              return;
            }}
            if (attempts >= 30) clearInterval(timer);
          }}, 100);
        }})();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


def _reset_inbound_batch() -> None:
    """执行 reset_inbound_batch。"""
    st.session_state[TRAY_INPUT_KEY] = ""
    st.session_state.pop(INBOUND_TRAY_KEY, None)
    st.session_state.pop(INBOUND_CAPACITY_KEY, None)
    st.session_state.pop(INBOUND_ERROR_KEY, None)
    st.session_state.pop(INBOUND_MESSAGE_KEY, None)
    st.session_state[INBOUND_SUBMITTED_KEY] = False
    st.session_state[INBOUND_TOKEN_KEY] = (
        int(st.session_state.get(INBOUND_TOKEN_KEY, 0)) + 1
    )


def _reset_inbound_for_product_change() -> None:
    """执行 reset_inbound_for_product_change。"""
    st.session_state.pop(INBOUND_PROCESS_KEY, None)
    st.session_state.pop(INBOUND_STEP_KEY, None)
    st.session_state.pop(INBOUND_STEP_NO_KEY, None)
    _reset_inbound_batch()


def _reset_inbound_for_process_change() -> None:
    """切换工艺时清空工序和扫码批次。"""
    st.session_state.pop(INBOUND_STEP_KEY, None)
    st.session_state.pop(INBOUND_STEP_NO_KEY, None)
    _reset_inbound_batch()


def _reset_inbound_for_step_change() -> None:
    """执行 reset_inbound_for_step_change。"""
    _reset_inbound_batch()


def _barcode_keys(token: int, capacity: int) -> list[tuple[int, str, str]]:
    """执行 barcode_keys。"""
    return [
        (
            index,
            f"workbench_barcode_{token}_{index}",
            f"workbench_barcode_enabled_{token}_{index}",
        )
        for index in range(1, capacity + 1)
    ]


def _barcode_widget_key(
    token: int,
    index: int,
    *,
    enabled: bool,
    submitted: bool,
) -> str:
    """执行 barcode_widget_key。"""
    if submitted:
        return f"workbench_barcode_locked_{token}_{index}"
    prefix = "workbench_barcode_input" if enabled else "workbench_barcode_disabled"
    return f"{prefix}_{token}_{index}"


def _preview_capacity(trays: list[dict], allowed_models: list[str]) -> int:
    """执行 preview_capacity。"""
    allowed = {model.casefold() for model in allowed_models}
    capacities = [
        int(tray.get("capacity") or 0)
        for tray in trays
        if bool(tray.get("enabled"))
        and _text(tray.get("tray_model")).casefold() in allowed
        and int(tray.get("capacity") or 0) > 0
    ]
    return max(capacities, default=0)


def _clear_inbound_inputs() -> None:
    """执行 clear_inbound_inputs。"""
    st.session_state[TRAY_INPUT_KEY] = ""
    st.session_state[INBOUND_SUBMITTED_KEY] = False
    st.session_state.pop(INBOUND_TRAY_KEY, None)
    st.session_state.pop(INBOUND_CAPACITY_KEY, None)
    st.session_state.pop(INBOUND_ERROR_KEY, None)
    st.session_state.pop(INBOUND_MESSAGE_KEY, None)
    st.session_state[INBOUND_TOKEN_KEY] = (
        int(st.session_state.get(INBOUND_TOKEN_KEY, 0)) + 1
    )
    st.session_state[INBOUND_FOCUS_KEY] = TRAY_INPUT_KEY
