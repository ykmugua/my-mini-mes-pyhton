"""用户账号仓储：只保存账号业务字段与密码哈希。"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets

from sqlalchemy import delete, select

from .. import constants
from .base import Conn, rows_to_dicts, with_conn, with_read_conn
from .. import engine as eg

PBKDF2_ITERATIONS = 240_000


def hash_password(password: str, *, salt: str | None = None) -> str:
    """生成 salted PBKDF2 密码哈希。"""
    safe_salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), safe_salt.encode("utf-8"), PBKDF2_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${safe_salt}${digest}"


def verify_password(password: str, encoded: str) -> bool:
    """验证密码；任何格式错误都返回 False。"""
    try:
        algorithm, iterations_text, salt, digest = str(encoded).split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iterations_text)
        ).hex()
        return hmac.compare_digest(candidate, digest)
    except (ValueError, TypeError):
        return False


def _public(row) -> dict:
    """返回不含密码哈希的账号信息。"""
    return {
        "username": row["username"],
        "role": row["role"],
        "display_name": row.get("display_name") or "",
        "enabled": bool(row.get("enabled", 1)),
    }


def ensure_initial_users() -> None:
    """初始化 admin 与 guest 账号；已存在则不覆盖。"""
    from .. import config

    admin_password = os.environ.get("MES_ADMIN_PASSWORD", "admin").strip() or "admin"
    with with_conn() as conn:
        if conn.execute(select(eg.users.c.id).where(eg.users.c.username == constants.USERNAME_ADMIN)).fetchone() is None:
            conn.execute(eg.users.insert().values(
                username=constants.USERNAME_ADMIN,
                password_hash=hash_password(admin_password),
                role=constants.ROLE_ADMIN,
                display_name="管理员",
                enabled=1,
                created_at=config.timezone().key,
                updated_at=config.timezone().key,
            ))
        if conn.execute(select(eg.users.c.id).where(eg.users.c.username == constants.USERNAME_GUEST)).fetchone() is None:
            conn.execute(eg.users.insert().values(
                username=constants.USERNAME_GUEST,
                password_hash=hash_password(secrets.token_hex(16)),
                role=constants.ROLE_GUEST,
                display_name="访客",
                enabled=1,
                created_at=config.timezone().key,
                updated_at=config.timezone().key,
            ))


def authenticate(username: str, password: str) -> dict | None:
    """校验账号密码，返回公开账号信息；失败返回 None。"""
    with with_read_conn() as conn:
        row = conn.execute(select(eg.users).where(eg.users.c.username == username)).fetchone()
        if row is None or not bool(row["enabled"]) or row["role"] == constants.ROLE_GUEST:
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        return _public(row)


def list_users() -> list[dict]:
    """列出全部账号（不含密码哈希）。"""
    with with_read_conn() as conn:
        return [_public(row) for row in rows_to_dicts(conn.execute(select(eg.users).order_by(eg.users.c.id)).fetchall())]


def create_user(username: str, password: str, role: str, display_name: str = "") -> dict:
    """创建账号。"""
    from .. import db

    with with_conn() as conn:
        now = db.utc_now_iso()
        existing = conn.execute(select(eg.users.c.id).where(eg.users.c.username == username)).fetchone()
        if existing is not None:
            raise ValueError("账号已存在")
        values = dict(
            username=username, password_hash=hash_password(password), role=role,
            display_name=display_name, enabled=1, created_at=now, updated_at=now,
        )
        if existing is None:
            conn.execute(eg.users.insert().values(**values))
    return {"username": username, "role": role, "display_name": display_name, "enabled": True}


def delete_user(username: str) -> None:
    """删除账号；禁止删除 admin 和 guest。"""
    with with_conn() as conn:
        if username in {constants.USERNAME_ADMIN, constants.USERNAME_GUEST}:
            raise ValueError("内置账号不能删除")
        result = conn.execute(eg.users.delete().where(eg.users.c.username == username))
        if not result.rowcount:
            raise ValueError("账号不存在")


def set_role(username: str, role: str) -> dict:
    """设置账号角色；admin 角色不可降级或删除。"""
    from .. import db

    with with_conn() as conn:
        row = conn.execute(select(eg.users).where(eg.users.c.username == username)).fetchone()
        if row is None:
            raise ValueError("账号不存在")
        if username == constants.USERNAME_ADMIN and role != constants.ROLE_ADMIN:
            raise ValueError("admin 角色不能修改")
        if row["role"] == constants.ROLE_GUEST or username == constants.USERNAME_GUEST:
            raise ValueError("guest 角色不能修改")
        conn.execute(eg.users.update().where(eg.users.c.username == username).values(
            role=role, updated_at=db.utc_now_iso()
        ))
    return {"username": username, "role": role}


def set_password(username: str, password: str) -> None:
    """重置账号密码。"""
    from .. import db

    with with_conn() as conn:
        result = conn.execute(eg.users.update().where(eg.users.c.username == username).values(
            password_hash=hash_password(password), updated_at=db.utc_now_iso()
        ))
        if not result.rowcount:
            raise ValueError("账号不存在")
