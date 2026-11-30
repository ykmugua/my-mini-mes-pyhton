"""用例：工件解锁（ProductFlow.db 工件锁 + 流转锁）。"""

from __future__ import annotations

from .. import db
from ..domain import InvariantViolation
from ..domain.workpiece.model import Workpiece, UnlockOutcome
from ..repositories import active_product_repo, log_repo, product_flow_store, report_route, workpiece_repo
from ..repositories.base import with_product_flow_conn


def execute(*, wp_row, operator: str, reason: str, confirmed: bool, now: str, target_step=None, note=None) -> dict:
    """事务边界：校验 → 解锁（如有）→ 写流转库。"""
    wp = Workpiece.from_row(wp_row)

    if not reason or not reason.strip():
        raise InvariantViolation("解锁原因不能为空")
    if not confirmed:
        raise InvariantViolation("必须勾选确认后才能解锁")

    with with_product_flow_conn() as conn:
        overview = product_flow_store.get_overview_by_barcode(wp.workpiece, conn=conn)
    # ProductFlow 中的 lock 与工件锁共用列表；只有流转锁时也允许人工放行。
    flow_only = (not wp.locked) and (
        str((overview or {}).get("board_status") or "").lower() == "lock"
    )
    if flow_only:
        outcome = UnlockOutcome(
            workpiece=wp.workpiece,
            previous_lock_reason=str(
                (overview or {}).get("last_report_note") or "ProductFlow lock"
            ),
            operator=operator,
            reason=reason,
            device_id=wp.current_device,
            unlocked_at=now,
        )
    else:
        outcome = wp.unlock(operator=operator, reason=reason, confirmed=confirmed, now=now)

    with with_product_flow_conn() as conn:
        log_repo.insert_unlock_log(
            conn,
            {
                "workpiece": outcome.workpiece,
                "operator": operator,
                "reason": reason,
                "device_id": wp.current_device,
                "lock_reason": outcome.previous_lock_reason,
                "unlocked_at": now,
            },
        )
        if not flow_only:
            workpiece_repo.unlock_workpiece_row(
                conn,
                workpiece=outcome.workpiece,
                operator=operator,
                reason=reason,
                now=now,
            )

        active_row = active_product_repo.get_active(outcome.workpiece, conn=conn)
        resolved_step = (
            str(target_step)
            if target_step
            else str(
                (active_row or {}).get("current_step")
                or (overview or {}).get("current_step")
                or ""
            )
        )

        # 写产品流转库：手动解锁
        info = report_route.step_for_station(wp.current_device or "", conn)
        product_flow_store.upsert_flow(
            barcode=outcome.workpiece,
            componentcode=wp_row.get("product") or "",
            board_status="normal",
            step_no=resolved_step or ((info or {}).get("step_no") or ""),
            next_step="",
            device="手动解锁",
            note=(note or reason or "unlock"),
            changed_at=now,
            conn=conn,
        )
        if active_row is not None:
            active_product_repo.upsert({
                **active_row,
                "barcode": outcome.workpiece,
                "componentcode": active_row.get("componentcode") or wp_row.get("product") or "",
                "board_status": "normal",
                "current_step": resolved_step,
                "last_report_device": "手动解锁",
                "last_report_note": (note or reason or "unlock"),
                "updated_at": now,
            }, conn=conn)

        data = workpiece_repo.public_workpiece(conn, outcome.workpiece)
        data["previous_lock_reason"] = outcome.previous_lock_reason
        data["unlock_log"] = {
            "workpiece": outcome.workpiece,
            "operator": operator,
            "reason": reason,
            "unlocked_at": now,
        }
        return data
