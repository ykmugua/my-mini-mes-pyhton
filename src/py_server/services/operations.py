"""测试结果、联锁、锁定与上游规则。"""

from __future__ import annotations

from .. import config, db
from ..application import report_test_result as _report_test_result_uc, unlock_workpiece as _unlock_workpiece_uc
from ..domain import ConflictError as DomainConflictError, InvariantViolation
from ..domain.interlock.policy import InterlockPolicy, InterlockReason
from ..domain.workpiece.model import Workpiece
from ..repositories import active_product_repo, log_repo, product_flow_store, upstream_repo, workpiece_repo
from ..repositories.base import Conn, with_read_conn
from datetime import timedelta
from typing import Iterable
from .common import ConflictError, NotFoundError, ValidationError, _clean_text, _read, _tx
from .programs import _resolve_product


def _evaluate_trust(
    conn: Conn,
    device_id: str,
    product: str | None,
    reported_version=None,
    reported_sha256=None,
):
    """委托 application 的领域策略实现可信性判定。"""
    trusted, reason, binding = _report_test_result_uc.evaluate_trust(
        conn,
        device_id=device_id,
        product=product,
        reported_version=reported_version,
        reported_sha256=reported_sha256,
    )
    return trusted, reason, binding


def device_program_trust(device_id: str, product: str | None = None) -> dict:
    """执行 device_program_trust。"""
    with _read() as conn:
        trusted, reason, binding = _evaluate_trust(conn, device_id, product)
        return {
            "device_id": device_id,
            "product": binding["product"] if binding else (product or None),
            "trusted": trusted,
            "reason": reason,
            "binding_version": binding["program_version"] if binding else None,
        }


def _get_workpiece(conn: Conn, workpiece: str):
    """执行 get_workpiece。"""
    return workpiece_repo.get_workpiece(conn, workpiece)


def _workpiece_public(conn: Conn, workpiece: str) -> dict:
    """执行 workpiece_public。"""
    return workpiece_repo.public_workpiece(conn, workpiece)


def _upstream_devices(conn: Conn, product: str, device_id: str) -> list[str]:
    """执行 upstream_devices。"""
    return upstream_repo.upstream_devices(conn, product, device_id)


def _has_trusted_pass(conn: Conn, workpiece: str, device_id: str, product: str) -> bool:
    """执行 has_trusted_pass。"""
    return upstream_repo.has_trusted_pass(
        conn, workpiece=workpiece, device_id=device_id, product=product
    )


def _lock_workpiece(conn: Conn, workpiece, device_id, reason, now) -> None:
    """执行 lock_workpiece。"""
    workpiece_repo.lock_workpiece(
        conn, workpiece=workpiece, device_id=device_id, reason=reason, now=now
    )


def report_test_result(
    *,
    workpiece,
    device_id,
    test_item,
    result,
    measured_value=None,
    program_version=None,
    program_sha256=None,
    product=None,
    tested_at=None,
) -> dict:
    """上报test_result。"""
    workpiece = _clean_text(workpiece, "工件码", max_len=128)
    device_id = _clean_text(device_id, "设备 ID")
    test_item = _clean_text(test_item, "测试项", max_len=128)
    result = (result or "").strip().upper()
    if result not in ("PASS", "FAIL"):
        raise ValidationError("判定结果只能是 PASS 或 FAIL")
    measured_text = "" if measured_value is None else str(measured_value)
    server_now = db.utc_now()
    parsed_tested_at = db.parse_ts(tested_at) or server_now
    max_future = server_now + timedelta(seconds=config.max_future_skew_seconds())
    tested_at_adjusted = parsed_tested_at > max_future
    if tested_at_adjusted:
        parsed_tested_at = server_now
    tested_at_iso = db.to_iso(parsed_tested_at)
    now = db.utc_now_iso()

    try:
        return _report_test_result_uc.execute(
            workpiece=workpiece,
            device_id=device_id,
            test_item=test_item,
            result=result,
            measured_text=measured_text,
            tested_at_iso=tested_at_iso,
            now=now,
            parsed_tested_at=parsed_tested_at,
            tested_at_adjusted=tested_at_adjusted,
            product=product,
            program_version=program_version,
            program_sha256=program_sha256,
            ValidationError=ValidationError,
            ConflictError=ConflictError,
        )
    except DomainConflictError as exc:
        raise ConflictError(str(exc)) from exc
    except InvariantViolation as exc:
        raise ValidationError(str(exc)) from exc


def interlock_check(
    workpiece: str, device_id: str | None = None, product: str | None = None
) -> dict:
    """执行 interlock_check。"""
    workpiece = _clean_text(workpiece, "工件码", max_len=128)
    with _read() as conn:
        flow_conn = conn
        wp_row = _get_workpiece(flow_conn, workpiece)
        wp = Workpiece.from_row(wp_row) if wp_row else None
        from ..repositories import flow_store

        last_unlock = flow_store.last_unlock(flow_conn, workpiece)
        if wp is not None and last_unlock:
            wp.manual_release_at = last_unlock["unlocked_at"]
            wp.unlock_by = last_unlock["operator"]
            wp.unlock_reason = last_unlock["reason"]
        device_id = (device_id or "").strip() or (
            (wp.current_device or "") if wp else ""
        )
        wp_product = (
            (wp_row.get("product") or wp_row.get("component_code")) if wp_row else None
        )
        resolved_product = _resolve_product(conn, device_id, product, wp_product)
        requested_product = str(product).strip() if product else ""
        product_mismatch = (
            f"工件 {workpiece} 属于产品 {wp_row['product']}，与请求产品 {requested_product} 不一致"
            if wp_row
            and wp_product
            and requested_product
            and requested_product != wp_product
            else ""
        )
        trusted, trust_reason, binding = _evaluate_trust(
            conn, device_id, resolved_product or None
        )
        if binding and not resolved_product:
            resolved_product = binding["product"]
        upstreams = _upstream_devices(conn, resolved_product, device_id)
        trusted_pass = tuple(
            up
            for up in upstreams
            if _has_trusted_pass(conn, workpiece, up, resolved_product)
        )
        from ..domain.trust.verdict import TrustReason, TrustVerdict

        trust_verdict = TrustVerdict(
            trusted, TrustReason.OK if trusted else TrustReason.NO_REPORT
        )

        decision = InterlockPolicy.evaluate(
            workpiece=wp,
            device_id=device_id or None,
            product=resolved_product or None,
            trust=trust_verdict,
            upstreams=tuple(upstreams),
            trusted_pass_upstreams=trusted_pass,
            trust_detail=trust_reason,
            product_mismatch=product_mismatch,
        )
        base = {
            "workpiece": workpiece,
            "device_id": device_id or None,
            "product": resolved_product or None,
            "checked_at": db.utc_now_iso(),
            "status": wp_row["status"] if wp_row else "PENDING",
            "locked": bool(wp and wp.locked),
            "lock_reason": wp_row["lock_reason"] if wp_row else None,
            "upstream_required": upstreams,
        }
        result = {
            **base,
            "allowed": decision.allowed,
            "reason": decision.detail,
            "upstream_missing": list(decision.upstream_missing),
            "device_trusted": trusted,
            "manual_release": decision.manual_release,
        }
        # 文案兜底：保持旧接口对 allowed=True 的空 reason
        if decision.reason is InterlockReason.OK:
            result["reason"] = ""
        return result


def list_locked_workpieces() -> list[dict]:
    """列出工件锁与流转锁，并补充其在制上下文。"""
    locked = workpiece_repo.list_locked()
    workpieces_by_barcode = {str(item.get("workpiece") or ""): item for item in locked}
    active_by_barcode = {
        str(row.get("barcode") or ""): row for row in active_product_repo.list_active()
    }
    overview_by_barcode = {
        str(row.get("barcode") or ""): row for row in product_flow_store.list_overview()
    }
    barcodes = set(workpieces_by_barcode)
    barcodes.update(
        barcode
        for barcode, row in overview_by_barcode.items()
        if barcode and str(row.get("board_status") or "").lower() == "lock"
    )
    if not barcodes:
        return []
    result = []
    for barcode in sorted(barcodes):
        overview = overview_by_barcode.get(barcode, {})
        item = workpieces_by_barcode.get(barcode) or {
            "workpiece": barcode,
            "product": overview.get("componentcode") or "",
            "current_device": overview.get("last_report_device") or "",
            "status": "FAIL",
            "lock_reason": overview.get("last_report_note") or "流转状态锁定",
            "locked_at": overview.get("updated_at") or "",
        }
        active = active_by_barcode.get(barcode, {})
        traycode = str(active.get("traycode") or overview.get("traycode") or "/")
        result.append(
            {
                **item,
                "barcode": barcode,
                "componentcode": str(
                    active.get("componentcode")
                    or overview.get("componentcode")
                    or item.get("product")
                    or ""
                ),
                "process_code": str(
                    active.get("process_code") or overview.get("process_code") or ""
                ),
                "traycode": traycode or "/",
                "tray_slot": str(
                    active.get("tray_slot") or overview.get("tray_slot") or "/"
                ),
                "board_status": str(
                    active.get("board_status") or overview.get("board_status") or "lock"
                ),
                "current_step": str(
                    active.get("current_step") or overview.get("current_step") or ""
                ),
                "next_step": str(active.get("next_step") or ""),
                "last_report_device": str(
                    active.get("last_report_device")
                    or overview.get("last_report_device")
                    or item.get("current_device")
                    or ""
                ),
                "last_report_note": str(
                    active.get("last_report_note")
                    or overview.get("last_report_note")
                    or ""
                ),
                "updated_at": str(
                    active.get("updated_at") or overview.get("updated_at") or ""
                ),
                "active": bool(active),
            }
        )
    return result


def unlock_workpiece(
    workpiece, operator, reason, confirmed=False, target_step=None, note=None
) -> dict:
    """解锁workpiece。"""
    workpiece = _clean_text(workpiece, "工件码", max_len=128)
    operator = _clean_text(operator, "解锁人", max_len=64)
    reason = _clean_text(reason, "解锁原因", max_len=512)
    if not confirmed:
        raise ValidationError("必须勾选确认后才能解锁")
    now = db.utc_now_iso()
    with with_read_conn() as conn:
        wp_row = _get_workpiece(conn, workpiece)
    if wp_row is None:
        overview = product_flow_store.get_overview_by_barcode(workpiece)
        if overview is None:
            raise NotFoundError(f"工件 {workpiece} 不存在")
        if str(overview.get("board_status") or "").lower() != "lock":
            raise NotFoundError(f"工件 {workpiece} 当前未处于锁定状态")
        wp_row = {
            "workpiece": workpiece,
            "product": overview.get("componentcode") or None,
            "current_device": overview.get("last_report_device") or None,
            "status": "FAIL",
            "lock_reason": overview.get("last_report_note") or "流转状态锁定",
            "locked_at": overview.get("updated_at") or None,
            "lock_device": overview.get("last_report_device") or None,
        }
    try:
        return _unlock_workpiece_uc.execute(
            wp_row=wp_row,
            operator=operator,
            reason=reason,
            confirmed=confirmed,
            now=now,
            target_step=target_step,
            note=note,
        )
    except InvariantViolation as exc:
        raise ValidationError(str(exc)) from exc


def list_unlock_logs(limit: int = 50) -> list[dict]:
    """列出unlock_logs。"""
    return log_repo.list_unlock_logs(limit=limit)


def list_upstream_rules() -> list[dict]:
    """列出upstream_rules。"""
    return upstream_repo.list_rules()


def replace_upstream_rules(rows: Iterable[dict]) -> int:
    """替换upstream_rules。"""
    cleaned: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for index, raw in enumerate(rows, start=1):
        product = (
            "" if raw.get("product") is None else str(raw.get("product"))
        ).strip()
        device_id = _clean_text(raw.get("device_id"), f"第 {index} 行设备标识")
        upstream = _clean_text(raw.get("upstream_device_id"), f"第 {index} 行前道设备")
        if device_id == upstream:
            raise ValidationError(f"第 {index} 行：前道设备不能是设备自身")
        key = (product, device_id, upstream)
        if key in seen:
            raise ValidationError(f"第 {index} 行：配置重复")
        seen.add(key)
        cleaned.append(
            {"product": product, "device_id": device_id, "upstream_device_id": upstream}
        )
    with _tx() as conn:
        upstream_repo.replace_rules(conn, cleaned)
    return len(cleaned)
