"""三层开放变量数据接口。"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Query
from pydantic import BaseModel, Field

from .... import open_variables
from ....repositories import open_variable_repo

router = APIRouter(tags=["open_variables"])


class OpenVariablesPatch(BaseModel):
    """开放变量批量更新请求。"""
    set: dict[str, Any] = Field(default_factory=dict)
    delete: list[str] = Field(default_factory=list)


def _ok(data: Any) -> dict:
    return {"code": 0, "data": data}


def _error(code: int, msg: str) -> dict:
    return {"code": code, "msg": msg}


@router.get("/api/open-variables/query")
def query_open_variables(
    path: Annotated[str | None, Query(description="点分路径；不传返回完整数据")] = None,
) -> dict:
    """按路径读取开放变量；支持叶子、子树和全量。"""
    if path is None or path == "":
        return _ok(open_variable_repo.load())
    try:
        rows = open_variable_repo.list_rows()
        exact = next((row for row in rows if row["name"] == path), None)
        if exact is not None:
            return _ok(exact["value"])
        subtree = open_variable_repo.load(prefix=path)
        if not subtree:
            return _error(404, f'path "{path}" not found')
        return _ok(subtree)
    except open_variables.PathNotFound:
        return _error(404, f'path "{path}" not found')
    except ValueError as exc:
        return _error(400, str(exc))


@router.patch("/api/open-variables/update")
def update_open_variables(payload: Annotated[OpenVariablesPatch, Body()]) -> dict:
    """按路径批量设置和删除开放变量，返回更新后的完整数据。"""
    try:
        for path in payload.set:
            open_variables.validate_path(path)
        for path in payload.delete:
            open_variables.validate_path(path)
        for path, value in payload.set.items():
            open_variable_repo.set_value(path, value)
        for path in payload.delete:
            open_variable_repo.delete_path(path)
    except ValueError as exc:
        return _error(400, str(exc))
    return _ok(open_variable_repo.load())


@router.get("/api/ui/open-variables")
def ui_list_open_variables(prefix: str = "") -> dict:
    """UI 列表：按叶子返回开放变量行。"""
    return _ok(open_variable_repo.list_rows(prefix=prefix))
