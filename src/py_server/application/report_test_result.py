"""用例：单条测试结果的上报与工件联锁状态更新。

可信性证据来自 test_records/test_record_details；工件锁状态写在 flow_workpieces，
本用例不再保存独立的单条测试结果表。
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from .. import config, db
from ..domain.trust.binding import Binding
from ..domain.trust.policy import ProgramTrustPolicy
from ..domain.workpiece.model import WorkpieceStatus
from ..repositories import binding_repo, workpiece_repo
from ..repositories.base import with_conn, with_read_conn


def evaluate_trust(
    conn,
    *,
    device_id: str,
    product: str | None,
    reported_version: str | None,
    reported_sha256: str | None,
) -> tuple[bool, str, Any | None]:
    """用纯领域策略计算可信性。"""
    if not product or product == "UNKNOWN":
        single = binding_repo.try_binding(conn, device_id, None)
        if single is None:
            return False, f"设备 {device_id} 未配置程序绑定", None
        product = str(dict(single).get("product_model") or dict(single).get("product") or "")
    if binding_repo.binding_count(conn, device_id) > 1:
        return False, f"设备 {device_id} 绑定多个产品，无法确定程序版本，请指定 product", None
    binding_row = binding_repo.try_binding(conn, device_id, product)
    if binding_row is None:
        return False, f"设备 {device_id} 未配置程序绑定", None
    binding = Binding.from_row(binding_row)
    verdict = ProgramTrustPolicy.evaluate(
        binding=binding,
        reported_version=reported_version,
        reported_sha256=reported_sha256,
    )
    if verdict.trusted:
        return True, "", binding_row
    fp = ProgramTrustPolicy.merge_fingerprint(reported_version, reported_sha256, binding)
    version, sha = fp.version or "", fp.sha256 or ""
    reasons: list[str] = []
    if not version:
        reasons.append("设备未上报程序版本")
    elif version != binding.program_version:
        reasons.append(f"程序版本 {version} 与绑定版本 {binding.program_version} 不一致")
    if not sha:
        reasons.append("设备未上报程序校验和")
    elif sha != binding.sha256.lower():
        reasons.append("程序校验和与绑定不一致")
    if binding.self_check_failed:
        reasons.append("设备最近一次程序校验失败")
    return False, "；".join(reasons), binding_row


def execute(
    *,
    workpiece: str,
    device_id: str,
    test_item: str,
    result: str,
    measured_text: str,
    tested_at_iso: str,
    now: str,
    parsed_tested_at,
    tested_at_adjusted: bool,
    product: str | None,
    program_version: str | None,
    program_sha256: str | None,
    ValidationError,
    ConflictError,
) -> dict:
    """按单条明细更新工件可信/联锁状态。"""
    with with_conn() as conn:
        flow_conn = conn
        mes_conn = conn
        existing_wp = workpiece_repo.get_workpiece(flow_conn, workpiece)
        wp_data = dict(existing_wp) if isinstance(existing_wp, dict) else None
        requested_product = str(product).strip() if product else ""
        if (
            existing_wp
            and wp_data and wp_data.get("product")
            and requested_product
            and requested_product != wp_data.get("product")
        ):
            raise ValidationError(
                f"工件 {workpiece} 已属于产品 {wp_data.get('product')}，"
                f"不能以产品 {requested_product} 上报结果"
            )
        workpiece_repo.insert_workpiece_ignore(flow_conn, workpiece=workpiece, product=product or None, now=now)
        wp = workpiece_repo.get_workpiece(flow_conn, workpiece)
        resolved_product = requested_product or (wp.get("product") if isinstance(wp, dict) else "")
        if not resolved_product:
            products = binding_repo.binding_products(mes_conn, device_id)
            if len(products) == 1:
                resolved_product = products[0]
        if isinstance(wp, dict) and not wp.get("product") and resolved_product:
            workpiece_repo.set_workpiece_product(flow_conn, workpiece, resolved_product, now)

        trusted, untrusted_reason, binding = evaluate_trust(
            mes_conn,
            device_id=device_id,
            product=resolved_product or None,
            reported_version=program_version,
            reported_sha256=program_sha256,
        )
        if binding and not resolved_product:
            resolved_product = binding["product"]

        parsed_tested = parsed_tested_at
        parsed_now = db.parse_ts(now)
        stale = False
        if parsed_tested and parsed_now:
            delta = (parsed_now - parsed_tested).total_seconds()
            stale = delta > config.stale_tolerance_seconds()

        if stale:
            pass
        elif not trusted:
            workpiece_repo.lock_workpiece(
                flow_conn, workpiece=workpiece, device_id=device_id,
                reason=f"测试结果不可信（{untrusted_reason}）", now=now,
            )
        elif result == "FAIL":
            workpiece_repo.fail_workpiece(
                flow_conn, workpiece=workpiece, device_id=device_id,
                reason=f"测试项 {test_item} 判定 FAIL（设备 {device_id}）", now=now,
            )
        else:
            workpiece_repo.pass_workpiece(flow_conn, workpiece=workpiece, device_id=device_id, now=now)

        return {
            "accepted": True,
            "duplicate": False,
            "stale": stale,
            "tested_at": tested_at_iso,
            "test_item": test_item,
            "result": result,
            "trusted": trusted,
            "untrusted_reason": untrusted_reason or None,
            "workpiece_status": workpiece_repo.public_workpiece(flow_conn, workpiece),
        }
