"""开放性变量用例。"""

from __future__ import annotations

from ..repositories import open_variable_repo
from typing import Any
from .common import NotFoundError, ValidationError, _clean_text


def _variable_public(row: dict) -> dict:
    """兼容旧调用方的开放变量行格式。"""
    value = row.get("value")
    return {
        "name": row.get("name") or "",
        "type": "json",
        "value": value,
        "raw_value": row.get("raw_value") if "raw_value" in row else str(value),
        "last_device": "",
        "updated_at": row.get("updated_at") or "",
    }


def list_variables(prefix: str = "") -> list[dict]:
    """列出variables。"""
    return open_variable_repo.list_rows(prefix=prefix)


def get_variable(name: str, device_id: str | None = None) -> dict:
    """获取variable。"""
    data = open_variable_repo.load(prefix=name)
    if not data:
        raise NotFoundError(f"变量 {name} 不存在")
    value = data.get(name, data)
    return {"name": name, "type": "json", "value": value, "raw_value": str(value), "last_device": device_id or "", "updated_at": ""}


def add_variable(name: str, type_name: str, value: Any = None) -> dict:
    """执行 add_variable。"""
    from ..open_variables import validate_path

    validate_path(name)
    return open_variable_repo.set_value(name, value)


def set_variable(name: str, value: Any, device_id: str) -> dict:
    """设置variable。"""
    return open_variable_repo.set_value(name, value)


def _validate_variable_name(name: str) -> str:
    """执行 validate_variable_name。"""
    name = "" if name is None else str(name).strip()
    if not name:
        raise ValidationError("变量名不能为空")
    if not _VARIABLE_NAME_RE.match(name):
        raise ValidationError(
            "变量名只能包含英文字母、数字、下划线、点和短横线，且以字母或下划线开头（长度 ≤ 64）"
        )
    return name


def delete_variable(name: str) -> dict:
    """删除variable。"""
    open_variable_repo.delete_path(name)
    return {"name": name, "deleted": True}


def rename_variable(old_name: str, new_name: str) -> dict:
    """执行 rename_variable。"""
    old_name = _clean_text(old_name, "原变量名", max_len=64)
    new_name = _validate_variable_name(new_name)
    if old_name == new_name:
        return get_variable(old_name)
    value = get_variable(old_name)["value"]
    open_variable_repo.set_value(new_name, value)
    open_variable_repo.delete_path(old_name)
    return get_variable(new_name)


def update_variable_def(name: str, *, type_name: str | None, value: Any) -> dict:
    """编辑变量定义：可改类型与初始值（value=None 表示保持当前值）。"""
    name = _clean_text(name, "变量名", max_len=64)
    return set_variable(name, value, "")


def split_variable_name(name: str) -> tuple[str, str, str]:
    """把点分变量名拆成最多三段：第一层.第二层.第三层。

    不足三段时右侧补空串，保持兼容现有扁平变量（line_mode）与两段变量（line_2.ready-x）。
    超过三段时把第三段及之后合并为第三段，保证最多三层。
    """
    parts = str(name or "").split(".")
    if len(parts) > 3:
        parts = parts[:2] + [".".join(parts[2:])]
    parts += [""] * (3 - len(parts))
    return parts[0], parts[1], parts[2]


def variables_tree(variables: list[dict]) -> dict:
    """把扁平变量列表解析为最多三层的树：{"A": {"B": {"C": value}}}。"""
    tree: dict = {}
    for item in variables:
        path = str(item.get("name") or "").split(".")
        value = item.get("value")
        if not path or not path[0]:
            continue
        node = tree
        for part in path[:-1]:
            child = node.get(part)
            if not isinstance(child, dict):
                child = {}
                node[part] = child
            node = child
        node[path[-1]] = value
    return tree


def variables_tree_from_api(prefix: str = "") -> dict:
    """供 UI 树形接口调用：读取变量并组装成三层树。"""
    return open_variable_repo.load(prefix=prefix)
