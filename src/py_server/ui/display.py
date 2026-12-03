"""UI 表格显示辅助：统一隐藏内部代理键，只展示业务编号/名称快照。"""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st


def _is_internal_id_column(name: Any) -> bool:
    """判断是否为内部 ID 列。"""
    text = str(name).strip().lower()
    return text == "id" or text.endswith("_id")


def _as_frame(data: Any) -> pd.DataFrame:
    """把表格数据统一成 DataFrame。"""
    if isinstance(data, pd.DataFrame):
        return data
    return pd.DataFrame(data)


def dataframe(data: Any, *args: Any, **kwargs: Any) -> Any:
    """只读表格：渲染前移除内部 ID 列，保留快照列。"""
    frame = _as_frame(data)
    visible = frame.drop(
        columns=[column for column in frame.columns if _is_internal_id_column(column)]
    )
    return st.dataframe(visible, *args, **kwargs)


def data_editor(data: Any, *args: Any, **kwargs: Any) -> Any:
    """可编辑表格：隐藏内部 ID 列但保留数据，避免破坏保存逻辑。"""
    frame = _as_frame(data)
    config = dict(kwargs.pop("column_config", None) or {})
    for column in frame.columns:
        if _is_internal_id_column(column):
            config[column] = None
    if config:
        kwargs["column_config"] = config
    return st.data_editor(frame, *args, **kwargs)
