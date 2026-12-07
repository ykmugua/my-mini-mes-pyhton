"""三层开放变量路径读写工具。"""

from __future__ import annotations

from typing import Any


class PathNotFound(Exception):
    """读取路径不存在。"""


def _parts(path: str) -> list[str]:
    """解析并校验点分路径；最多 3 段，禁止空段。"""
    name = str(path or "").strip()
    if not name:
        raise ValueError("路径不能为空")
    parts = name.split(".")
    if len(parts) > 3:
        raise ValueError("路径最多三层")
    if any(not part for part in parts):
        raise ValueError("路径不能包含空层级")
    return parts


def validate_path(path: str) -> list[str]:
    """对外路径校验：最多三层且不能为空段。"""
    return _parts(path)


def get_by_path(data: dict[str, Any], path: str) -> Any:
    """按路径读取；不存在时抛 PathNotFound。"""
    node: Any = data
    for part in _parts(path):
        if not isinstance(node, dict) or part not in node:
            raise PathNotFound(path)
        node = node[part]
    return node


def set_by_path(data: dict[str, Any], path: str, value: Any) -> None:
    """按路径设置；中间节点不存在时创建空对象。"""
    parts = _parts(path)
    node: dict[str, Any] = data
    for part in parts[:-1]:
        child = node.get(part)
        if not isinstance(child, dict):
            child = {}
            node[part] = child
        node = child
    node[parts[-1]] = value


def delete_by_path(data: dict[str, Any], path: str) -> None:
    """按路径删除；路径不存在时静默忽略。"""
    parts = _parts(path)
    node: Any = data
    for part in parts[:-1]:
        if not isinstance(node, dict) or part not in node:
            return
        node = node[part]
    if isinstance(node, dict):
        node.pop(parts[-1], None)
