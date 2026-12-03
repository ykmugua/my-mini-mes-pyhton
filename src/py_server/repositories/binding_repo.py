"""程序绑定兼容层：新版设计已移除 program_bindings。

程序版本只作为工序资源与测试报告快照存在，不再维持设备/产品绑定表。
本模块保留空实现，避免旧页面/API 在过渡期直接崩溃。
"""

from __future__ import annotations

from typing import Any

from .. import engine  # noqa: F401
from .base import Conn


def list_bindings(conn: Conn | None = None) -> list[dict]:
    return []


def try_binding(conn: Conn, device_id: str, product: str | None) -> Any | None:
    return None


def binding_count(conn: Conn, device_id: str) -> int:
    return 0


def binding_products(conn: Conn, device_id: str) -> list[str]:
    return []


def upsert_binding(conn: Conn, row: dict, now: str) -> None:
    return None


def replace_bindings(conn: Conn, cleaned: list[dict], now: str) -> None:
    return None


def mark_pulled(conn: Conn, binding_id: int, now: str) -> None:
    return None


def insert_pull_log(conn: Conn, row: dict) -> None:
    return None


def update_reported_status(conn: Conn, binding_id: int, *, version, sha, reported_at, program_ok, now) -> None:
    return None


def insert_status_log(conn: Conn, row: dict) -> None:
    return None


def program_drift(conn: Conn | None = None) -> list[dict]:
    return []


def list_pull_logs(conn: Conn | None = None, limit: int = 50) -> list[dict]:
    return []


def list_status_logs(conn: Conn | None = None, limit: int = 50) -> list[dict]:
    return []
