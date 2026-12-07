"""开放变量仓储：按 key1/key2/key3 存叶子，读写时组装三层 JSON。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import delete, select

from .. import db, engine as eg
from .base import Conn, with_conn, with_read_conn

v = eg.variables


def _to_keys(path: str) -> tuple[str, str, str]:
    """把点分路径拆成三个 key；缺层用空串。"""
    parts = str(path or "").strip().split(".")
    keys = parts + [""] * (3 - len(parts))
    return keys[0], keys[1], keys[2]


def _to_path(key1: str, key2: str, key3: str) -> str:
    """把三个 key 组装成点分路径。"""
    return ".".join(part for part in (key1, key2, key3) if part)


def load(*, prefix: str = "", conn: Conn | None = None) -> dict[str, Any]:
    """读取开放变量；有 prefix 时只读对应子树。"""
    def _read(active: Conn) -> dict[str, Any]:
        stmt = select(v)
        if prefix:
            first, second, third = _to_keys(prefix)
            if second:
                stmt = stmt.where(v.c.key1 == first, v.c.key2 == second)
                if third:
                    stmt = stmt.where(v.c.key3 == third)
            else:
                stmt = stmt.where(v.c.key1 == first)
        rows = active.execute(stmt.order_by(v.c.key1, v.c.key2, v.c.key3)).fetchall()
        tree: dict[str, Any] = {}
        for row in rows:
            keys = (row["key1"], row["key2"], row["key3"])
            path = [key for key in keys if key]
            if not path:
                continue
            try:
                value = json.loads(row["value_json"])
            except (TypeError, ValueError):
                value = row["value_json"]
            node = tree
            for key in path[:-1]:
                child = node.get(key)
                if not isinstance(child, dict):
                    child = {}
                    node[key] = child
                node = child
            node[path[-1]] = value
        if prefix:
            node: Any = tree
            for key in [part for part in prefix.split(".") if part]:
                if not isinstance(node, dict) or key not in node:
                    return {}
                node = node[key]
            return node if isinstance(node, dict) else {prefix: node}
        return tree
    if conn is not None:
        return _read(conn)
    with with_read_conn() as own:
        return _read(own)


def list_rows(*, prefix: str = "", conn: Conn | None = None) -> list[dict[str, Any]]:
    """按叶子列出开放变量，供 UI 表格使用。"""
    def _read(active: Conn) -> list[dict[str, Any]]:
        stmt = select(v)
        if prefix:
            first, second, third = _to_keys(prefix)
            if second:
                stmt = stmt.where(v.c.key1 == first, v.c.key2 == second)
                if third:
                    stmt = stmt.where(v.c.key3 == third)
            else:
                stmt = stmt.where(v.c.key1 == first)
        rows = active.execute(stmt.order_by(v.c.key1, v.c.key2, v.c.key3)).fetchall()
        result: list[dict[str, Any]] = []
        for row in rows:
            try:
                value = json.loads(row["value_json"])
            except (TypeError, ValueError):
                value = row["value_json"]
            result.append({
                "name": _to_path(row["key1"], row["key2"], row["key3"]),
                "value": value,
                "raw_value": row["value_json"],
                "updated_at": row["updated_at"] or "",
            })
        return result
    if conn is not None:
        return _read(conn)
    with with_read_conn() as own:
        return _read(own)


def set_value(path: str, value: Any, *, conn: Conn | None = None) -> dict[str, Any]:
    """按路径 upsert 单个叶子。"""
    def _write(active: Conn) -> dict[str, Any]:
        key1, key2, key3 = _to_keys(path)
        encoded = json.dumps(value, ensure_ascii=False, sort_keys=True)
        now = db.utc_now_iso()
        existing = active.execute(
            select(v.c.id).where(
                v.c.key1 == key1, v.c.key2 == key2, v.c.key3 == key3
            )
        ).fetchone()
        if existing is None:
            active.execute(v.insert().values(
                key1=key1, key2=key2, key3=key3,
                value_json=encoded, updated_at=now,
            ))
        else:
            active.execute(v.update().where(v.c.id == existing["id"]).values(
                value_json=encoded, updated_at=now,
            ))
        return {"name": path, "value": value, "updated_at": now}
    if conn is not None:
        return _write(conn)
    with with_conn() as own:
        return _write(own)


def delete_path(path: str, *, conn: Conn | None = None) -> None:
    """按路径删除叶子或子树；不存在时静默忽略。"""
    def _delete(active: Conn) -> None:
        key1, key2, key3 = _to_keys(path)
        stmt = delete(v).where(v.c.key1 == key1)
        if key2:
            stmt = stmt.where(v.c.key2 == key2)
            if key3:
                stmt = stmt.where(v.c.key3 == key3)
        active.execute(stmt)
    if conn is not None:
        _delete(conn)
        return
    with with_conn() as own:
        _delete(own)
