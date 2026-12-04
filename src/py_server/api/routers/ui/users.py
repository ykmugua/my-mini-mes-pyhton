"""UI 账号与登录接口。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .... import constants
from ....repositories import user_repo
from ...schemas import LoginIn, UserCreateIn, UserPasswordIn, UserRoleIn

router = APIRouter(tags=["ui_users"])


def _raise_bad_request(exc: ValueError) -> None:
    raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/api/ui/users")
def list_users() -> list[dict]:
    """列出账号（不含密码哈希）。"""
    return user_repo.list_users()


@router.post("/api/ui/users/login")
def login(payload: LoginIn) -> dict:
    """校验账号密码。"""
    user = user_repo.authenticate(payload.username.strip(), payload.password)
    if user is None:
        raise HTTPException(status_code=401, detail="账号或密码错误")
    return user


@router.post("/api/ui/users", status_code=201)
def create_user(payload: UserCreateIn) -> dict:
    """创建账号。"""
    if payload.role not in {constants.ROLE_ADMIN, constants.ROLE_ENGINEER, constants.ROLE_OPERATOR}:
        raise HTTPException(status_code=400, detail="角色无效")
    try:
        return user_repo.create_user(
            payload.username.strip(), payload.password, payload.role, payload.display_name.strip()
        )
    except ValueError as exc:
        _raise_bad_request(exc)


@router.delete("/api/ui/users/{username}")
def delete_user(username: str) -> dict:
    """删除账号。"""
    try:
        user_repo.delete_user(username.strip())
    except ValueError as exc:
        _raise_bad_request(exc)
    return {"username": username}


@router.patch("/api/ui/users/{username}/role")
def set_role(username: str, payload: UserRoleIn) -> dict:
    """设置账号角色。"""
    if payload.role not in {constants.ROLE_ADMIN, constants.ROLE_ENGINEER, constants.ROLE_OPERATOR}:
        raise HTTPException(status_code=400, detail="角色无效")
    try:
        return user_repo.set_role(username.strip(), payload.role)
    except ValueError as exc:
        _raise_bad_request(exc)


@router.patch("/api/ui/users/{username}/password")
def set_password(username: str, payload: UserPasswordIn) -> dict:
    """重置账号密码。"""
    try:
        user_repo.set_password(username.strip(), payload.password)
    except ValueError as exc:
        _raise_bad_request(exc)
    return {"username": username}
