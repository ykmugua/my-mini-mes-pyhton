"""进程内设备运行时状态；不落业务数据库。"""

from __future__ import annotations

import time

_testing_since: dict[str, int] = {}


def mark_testing(device_id: str) -> int:
    """标记设备开始测试，返回状态起始时间。"""
    now = int(time.time())
    _testing_since[device_id] = now
    return now


def testing_since(device_id: str) -> int | None:
    """读取设备测试开始时间。"""
    return _testing_since.get(device_id)


def clear_testing(device_id: str) -> None:
    """清除设备测试开始标记。"""
    _testing_since.pop(device_id, None)
