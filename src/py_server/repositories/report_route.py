"""上报路由：新版统一库不再按工站切换数据库。"""

from __future__ import annotations

from .base import Conn, with_read_conn


def step_for_station(station: str, conn: Conn | None = None) -> dict | None:
    """设备表不再维护工序；该接口保留兼容返回值，但始终返回 None。"""
    if conn is None:
        with with_read_conn() as c:
            return step_for_station(station, c)
    return None


