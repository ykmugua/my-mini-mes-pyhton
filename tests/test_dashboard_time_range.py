"""测试数据看板统计时间区间的规则测试。"""

from __future__ import annotations

from datetime import datetime

from py_server.ui import page_dashboard


def test_effective_stat_range_default_uses_now_each_call(monkeypatch):
    """默认模式每次调用都取新的当前时间，不固化结束时间。"""
    monkeypatch.setattr(page_dashboard.st, "session_state", {})
    first = datetime(2026, 11, 25, 10, 0, 0)
    second = datetime(2026, 11, 25, 10, 0, 1)

    monkeypatch.setattr(page_dashboard, "datetime", type(
        "FixedDateTime",
        (),
        {"now": staticmethod(lambda: first)},
    ))
    start, end = page_dashboard._effective_stat_range()
    assert start == first.replace(hour=0, minute=0, second=0, microsecond=0)
    assert end == first

    monkeypatch.setattr(page_dashboard, "datetime", type(
        "FixedDateTime",
        (),
        {"now": staticmethod(lambda: second)},
    ))
    start, end = page_dashboard._effective_stat_range()
    assert start == second.replace(hour=0, minute=0, second=0, microsecond=0)
    assert end == second


def test_effective_stat_range_ignores_stale_custom_range(monkeypatch):
    """旧自定义区间必须被忽略，设备页和工序页始终统计当天。"""
    now = datetime(2026, 11, 25, 14, 30, 0)
    state = {
        "stat_range_mode": "custom",
        "stat_range_start": datetime(2026, 11, 1, 0, 0, 0),
        "stat_range_end": datetime(2026, 11, 10, 0, 0, 0),
    }
    monkeypatch.setattr(page_dashboard.st, "session_state", state)

    real_datetime = page_dashboard.datetime

    class FixedDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(page_dashboard, "datetime", FixedDateTime)

    start, end = page_dashboard._effective_stat_range()
    assert start == now.replace(hour=0, minute=0, second=0, microsecond=0)
    assert end == now
