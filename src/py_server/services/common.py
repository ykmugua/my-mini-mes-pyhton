"""服务层公共异常、连接和输入清洗。"""

from __future__ import annotations

import re
from ..domain import DomainError
from ..repositories.base import with_conn as _with_conn, with_read_conn as _with_read
from contextlib import contextmanager
from typing import Any


class ServiceError(DomainError):
    """业务异常基类，API 层据此返回 4xx。"""

    status_code = 400


class ValidationError(ServiceError):
    """ValidationError 类。"""

    status_code = 400


class NotFoundError(ServiceError):
    """NotFoundError 类。"""

    status_code = 404


class ConflictError(ServiceError):
    """ConflictError 类。"""

    status_code = 409


@contextmanager
def _read():
    """执行 read。"""
    with _with_read() as conn:
        yield conn


@contextmanager
def _tx():
    """执行 tx。"""
    with _with_conn() as conn:
        yield conn


def _clean_text(value: Any, field: str, *, max_len: int = 128) -> str:
    """执行 clean_text。"""
    text = "" if value is None else str(value).strip()
    if not text:
        raise ValidationError(f"{field}不能为空")
    if len(text) > max_len:
        raise ValidationError(f"{field}长度不能超过 {max_len} 个字符")
    return text


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _clean_sha256(value: Any, field: str = "SHA256") -> str:
    """执行 clean_sha256。"""
    text = "" if value is None else str(value).strip().lower()
    if not text:
        raise ValidationError(f"{field}不能为空")
    if not _SHA256_RE.match(text):
        raise ValidationError(f"{field} 应为 64 位十六进制字符串")
    return text


def _clean_url(value: Any) -> str:
    """执行 clean_url。"""
    text = _clean_text(value, "下载 URL", max_len=512)
    if not (
        text.startswith("http://")
        or text.startswith("https://")
        or text.startswith("/")
    ):
        raise ValidationError("下载 URL 需以 http://、https:// 或 / 开头")
    return text
