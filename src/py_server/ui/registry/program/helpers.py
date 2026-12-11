"""程序注册校验、格式化和版本计算。"""

from __future__ import annotations

import pandas as pd
import re
import streamlit as st
from ..program_options import program_version_description
from typing import Any
from .constants import PULL_LOG_COLUMNS, STATUS_LOG_COLUMNS


def _download_href_with_headers(url: Any, headers: dict[str, Any] | None) -> str:
    """根据浏览器请求头把数据库下载地址转成可点击的 FastAPI 地址。"""
    text = _text(url)
    if not text:
        return ""
    path = ""
    for marker in ("/programs/", "/program-manifests/"):
        index = text.find(marker)
        if index >= 0:
            path = text[index:]
            break
    if not path:
        return text
    headers = headers or {}
    host = _text(headers.get("Host")) or _text(headers.get("host"))
    if not host:
        return path
    if host.startswith("["):
        ipv6_end = host.find("]")
        hostname = host[: ipv6_end + 1] if ipv6_end >= 0 else host
    else:
        hostname = host.rsplit(":", 1)[0] if ":" in host else host
    from .... import config

    scheme = _text(headers.get("X-Forwarded-Proto")) or _text(headers.get("x-forwarded-proto")) or "http"
    return f"{scheme}://{hostname}:{config.api_port()}{path}"


def _download_href(url: Any) -> str:
    """把数据库下载地址转成当前浏览器可访问的 FastAPI 地址。"""
    try:
        import streamlit as st

        return _download_href_with_headers(url, dict(st.context.headers))
    except Exception:
        return _download_href_with_headers(url, None)


def _text(value: Any) -> str:
    """执行 text。"""
    if value is None:
        return ""
    if isinstance(value, float) and pd.isna(value):
        return ""
    text = str(value).strip()
    return "" if text.lower() in {"nan", "none", "nat"} else text


def _integer(value: Any) -> int | None:
    """执行 integer。"""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _pull_log_frame(records: list[dict[str, Any]]) -> pd.DataFrame:
    """执行 pull_log_frame。"""
    rows = []
    for item in records:
        sha256 = _text(item.get("sha256"))
        rows.append(
            {
                "时间": _text(item.get("pulled_at")),
                "设备": _text(item.get("device_id")),
                "产品型号": _text(item.get("product")),
                "程序版本": _text(item.get("program_version")),
                "SHA256": f"{sha256[:16]}…" if sha256 else "",
            }
        )
    return pd.DataFrame(rows, columns=PULL_LOG_COLUMNS)


def _status_log_frame(records: list[dict[str, Any]]) -> pd.DataFrame:
    """执行 status_log_frame。"""
    rows = []
    for item in records:
        rows.append(
            {
                "时间": _text(item.get("reported_at")),
                "设备": _text(item.get("device_id")),
                "产品型号": _text(item.get("product")),
                "上报版本": _text(item.get("reported_version")),
                "可信": "是" if item.get("trusted") else "否",
                "原因": _text(item.get("reason")),
            }
        )
    return pd.DataFrame(rows, columns=STATUS_LOG_COLUMNS)


def _validate_program_rows(
    rows: list[dict[str, Any]],
    current: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    version_options: list[str],
    program_versions: list[dict[str, Any]],
) -> tuple[
    list[dict[str, Any]] | None,
    list[dict[str, Any]] | None,
    str | None,
]:
    """执行 validate_program_rows。"""
    current_by_id = {str(item.get("program_code", "")): item for item in current}
    valid_steps = {str(item["step_no"]) for item in steps}
    updated: list[dict[str, Any]] = []
    updated_versions = [{**item} for item in program_versions]
    used_names: set[str] = set()

    for row in rows:
        program_code = _text(row.get("程序号"))
        if not program_code:
            continue
        program = current_by_id.get(program_code)
        if program is None:
            return None, None, "程序记录已变化，请刷新页面后重试"

        name = _text(row.get("程序名"))
        version = _text(row.get("程序版本"))
        step_no = _text(row.get("所属工序"))
        sha_display = _text(row.get("SHA256"))
        if not name or not version:
            return None, None, "程序名和程序版本不能为空"
        if version not in version_options:
            return None, None, "请选择有效的程序版本"
        if step_no not in valid_steps:
            return None, None, "请选择有效的所属工序"
        if name.casefold() in used_names:
            return None, None, "程序名不能重复"
        used_names.add(name.casefold())

        original_sha = str(program["sha256"])
        sha256 = original_sha if sha_display == original_sha[:16] else sha_display
        if not sha256:
            return None, None, "SHA256 不能为空"

        entered_description = _text(row.get("版本说明"))
        if version != str(program["program_version"]):
            version_description = program_version_description(
                current, program_versions, program_code, version
            ) or entered_description
        else:
            version_description = entered_description

        _upsert_version_description(
            updated_versions, program_code, version, version_description
        )

        updated.append(
            {
                **program,
                "program_name": name,
                "program_version": version,
                "sha256": sha256,
                "step_no": str(step_no),
                "version_description": version_description,
            }
        )

    if not updated:
        return None, None, "至少需要保留一条程序记录"
    return updated, updated_versions, None


def _upsert_version_description(
    program_versions: list[dict[str, Any]],
    program_code: int | str,
    version: str,
    description: str,
    sha256: str = "",
    download_url: str = "",
) -> None:
    """执行 upsert_version_description。"""
    for item in program_versions:
        if (
            str(item.get("program_code", "")) == str(program_code)
            and item["program_version"] == version
        ):
            item["version_description"] = description
            if sha256:
                item["sha256"] = sha256
            if download_url:
                item["download_url"] = download_url
            return
    program_versions.append(
        {
            "program_code": program_code,
            "program_version": version,
            "version_description": description,
            "sha256": sha256,
            "download_url": download_url,
        }
    )


def _read_components(edited: pd.DataFrame) -> list[str]:
    """执行 read_components。"""
    return [
        component_no
        for value in edited.get("component_no", pd.Series(dtype="string")).tolist()
        if (component_no := _text(value))
    ]


def _increment_program_version(versions: list[str], bump: str) -> str:
    """按 MAJOR/MINOR/PATCH 生成下一个语义化版本号。"""
    major = minor = patch = 0
    found = False
    pattern = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")
    for version in versions:
        match = pattern.match(str(version).strip())
        if match:
            found = True
            major = max(major, int(match.group(1)))
            minor = max(minor, int(match.group(2)))
            patch = max(patch, int(match.group(3)))
    if not found:
        return "v1.0.0"
    if bump == "MAJOR":
        major, minor, patch = major + 1, 0, 0
    elif bump == "MINOR":
        minor, patch = minor + 1, 0
    else:
        patch += 1
    return f"v{major}.{minor}.{patch}"
