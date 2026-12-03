"""用例：工件解锁（flow_workpieces 工件锁 + flow_product_overview 流转锁）。"""

from __future__ import annotations

from .. import db, engine as eg
from sqlalchemy import select
from ..domain import InvariantViolation
from ..domain.workpiece.model import Workpiece, UnlockOutcome
from ..repositories import active_product_repo, flow_store, log_repo, workpiece_repo
from ..repositories.base import with_conn


def execute(*, wp_row, operator: str, reason: str, confirmed: bool, now: str, target_step=None, note=None) -> dict:
    """事务边界：校验 → 解锁（如有）→ 写流转库。"""
    wp = Workpiece.from_row(wp_row)

    if not reason or not reason.strip():
        raise InvariantViolation("解锁原因不能为空")
    if not confirmed:
        raise InvariantViolation("必须勾选确认后才能解锁")

    with with_conn() as conn:
        overview = flow_store.get_overview_by_barcode(wp.workpiece, conn=conn)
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

    with with_conn() as conn:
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
        # log_repo 已写入 flow_product_lock_logs，避免重复追加同一解锁事件。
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

        # 手动解锁只更新当前锁状态，不新增入站或过站事件。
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
        elif target_step:
            # 解锁后复投：只建立当前在制，不走普通首次入站事件。
            process_code = str(
                (overview or {}).get("process_code")
                or wp_row.get("product")
                or ""
            )
            process = conn.execute(
                select(eg.processes).where(eg.processes.c.process_code == process_code)
            ).fetchone() if process_code else None
            if process is None:
                process = conn.execute(select(eg.processes).order_by(eg.processes.c.id).limit(1)).fetchone()
            if process is not None:
                process_code = process["process_code"]
            flow_store.get_or_create_overview(
                conn,
                barcode=outcome.workpiece,
                process_code=process_code,
                flow_status="IN_PROCESS",
                current_step=str(target_step),
                next_step="",
                now=now,
            )
            flow_store.append_route_log(
                conn,
                barcode=outcome.workpiece,
                event_type="REENTRY",
                to_step=str(target_step),
                flow_status_after="IN_PROCESS",
                operator=operator,
                note=note or reason or "unlock reentry",
                occurred_at=now,
            )
            active_product_repo.upsert({
                "barcode": outcome.workpiece,
                "componentcode": wp_row.get("product") or "",
                "traycode": "/",
                "board_status": "normal",
                "process_code": process_code,
                "current_step": str(target_step),
                "last_report_device": "手动解锁",
                "last_report_note": note or reason or "unlock reentry",
                "updated_at": now,
            }, conn=conn)

        data = workpiece_repo.public_workpiece(conn, outcome.workpiece)
        data["status"] = "PENDING"
        data["unlock_by"] = operator
        data["unlock_reason"] = reason
        data["unlocked_at"] = now
        data["manual_release_at"] = now
        data["previous_lock_reason"] = outcome.previous_lock_reason
        data["unlock_log"] = {
            "workpiece": outcome.workpiece,
            "operator": operator,
            "reason": reason,
            "unlocked_at": now,
        }
        return data
