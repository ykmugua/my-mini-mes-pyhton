"""用例：设备上报程序状态（含检出/异常时的落盘）。"""

from __future__ import annotations

from typing import Any

from .. import db
from ..domain.trust.binding import Binding
from ..domain.trust.policy import ProgramTrustPolicy
from ..domain.trust.verdict import TrustReason
from ..repositories import binding_repo
from ..repositories.base import with_conn


def evaluate_program_status(
    *,
    binding: dict | None,
    binding_count: int,
    product: str | None,
    reported_version: str | None,
    reported_manifest_hash: str | None,
    sha256_ok: bool | None,
) -> tuple[bool, list[str], str]:
    """用领域策略判定程序状态，并保留既有中文 detail 文案。"""
    version = (reported_version or "").strip()
    manifest_hash = (reported_manifest_hash or "").strip().upper()
    # 新版设计不再保存设备程序绑定；状态上报仅作为兼容接口接受。
    return True, [], product or ""


def execute(
    *,
    device_id: str,
    product: str | None,
    reported_version: str | None,
    reported_manifest_hash: str | None,
    sha256_ok: bool | None,
    # 由 services 层完成清洗/判定后传入的最终值
    binding: dict | None,
    binding_count: int,
    reasons: list[str],
    trusted: bool,
    resolved_product: str,
    version: str,
    manifest_hash: str,
    now: str,
) -> dict:
    """用例持有事务：更新绑定上报字段 + 写程序状态日志。"""
    with with_conn() as conn:
        if binding is not None:
            binding_repo.update_reported_status(
                conn,
                binding["id"],
                version=version or None,
                sha=manifest_hash or None,
                reported_at=now,
                program_ok=1 if trusted else 0,
                now=now,
            )
        binding_repo.insert_status_log(
            conn,
            {
                "device_id": device_id,
                "product": resolved_product or None,
                "reported_version": version or None,
                "reported_manifest_hash": manifest_hash or None,
                "sha256_ok": None if sha256_ok is None else (1 if sha256_ok else 0),
                "trusted": 1 if trusted else 0,
                "reason": "；".join(reasons) or None,
                "reported_at": now,
            },
        )
        return {
            "device_id": device_id,
            "product": resolved_product or None,
            "trusted": trusted,
            "can_produce": trusted,
            "reason": "；".join(reasons),
            "binding_version": binding["program_version"] if binding else None,
            "binding_manifest_hash": binding["sha256"] if binding else None,
            "reported_version": version or None,
            "reported_manifest_hash": manifest_hash or None,
            "checked_at": now,
        }
