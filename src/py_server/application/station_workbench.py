"""工位操作台用例：手动入站与托盘解绑。"""

from __future__ import annotations

from .. import db
from ..repositories import active_product_repo, flow_store, workpiece_repo
from ..repositories.base import with_conn


def manual_inbound(
    *,
    rows: list[dict],
    now: str,
) -> None:
    """创建产品流转及工件主表记录。"""
    with with_conn() as conn:
        for row in rows:
            workpiece_repo.insert_workpiece_ignore(
                conn,
                workpiece=str(row["barcode"]),
                product=str(row["componentcode"]),
                now=now,
            )
        for row in rows:
            process_code = str(row.get("process_code") or "")
            step_no = str(row.get("step_no") or "") or None
            if not process_code:
                overview = flow_store.get_overview_by_barcode(str(row["barcode"]), conn=conn)
                process_code = str((overview or {}).get("process_code") or "")
            flow_store.get_or_create_overview(
                conn,
                barcode=str(row["barcode"]),
                process_code=process_code,
                flow_status="IN_PROCESS",
                current_step=step_no,
                next_step=str(row.get("next_step") or "") or None,
                now=now,
            )
            active_product_repo.upsert({
                **row,
                "current_step": row.get("step_no") or "",
                "updated_at": now,
            }, conn=conn)
            active = active_product_repo.get_active(str(row["barcode"]), conn=conn) or {}
            flow_store.append_route_log(
                conn,
                barcode=str(row["barcode"]),
                event_type="INBOUND",
                from_step="START",
                to_step=str(row.get("step_no") or "") or None,
                flow_status_after="IN_PROCESS",
                device_id=row.get("last_report_device") or None,
                operator=str(row.get("operator") or ""),
                note=str(row.get("note") or ""),
                occurred_at=now,
                traycode=active.get("traycode") or None,
                tray_slot=active.get("tray_slot") or None,
            )


def unbind_tray(*, traycode: str, operator: str, now: str) -> list[dict]:
    """解除托盘绑定并删除受影响产品的当前入线状态。"""
    with with_conn() as conn:
        deleted = active_product_repo.delete_tray(traycode, conn=conn)
        for row in deleted:
            flow_store.append_route_log(
                conn,
                barcode=row["barcode"],
                event_type="OFFLINE",
                flow_status_after="OFFLINE",
                device_id="托盘解绑",
                operator=operator,
                note="托盘解绑",
                occurred_at=now,
            )
        return deleted


def release_workpiece(*, barcode: str, operator: str, now: str) -> dict:
    """释放单个工件的当前载具占用，不影响同一载具上的其他工件。"""
    with with_conn() as conn:
        active = active_product_repo.get_active(barcode, conn=conn)
        if active is None:
            return {"barcode": barcode, "released": False}
        flow_store.append_route_log(
            conn,
            barcode=barcode,
            event_type="OFFLINE",
            flow_status_after="OFFLINE",
            device_id="工件释放",
            operator=operator,
            note="工件释放",
            occurred_at=now,
        )
        active_product_repo.delete_barcodes([barcode], conn=conn)
        return {"barcode": barcode, "released": True}


def downline_workpiece(*, barcode: str, operator: str, now: str) -> list[dict]:
    """无载具工件下线：写流转历史并删除当前在制记录。"""
    with with_conn() as conn:
        flow_store.append_route_log(
            conn,
            barcode=barcode,
            event_type="OFFLINE",
            flow_status_after="OFFLINE",
            device_id="工件下线",
            operator=operator,
            note="工件下线",
            occurred_at=now,
        )
        active_product_repo.delete_barcodes([barcode], conn=conn)
        return [{"barcode": barcode}]


def delete_product_flow(*, barcode: str) -> dict | None:
    """结束当前在制状态，保留流转快照、历史日志和测试报告。"""
    with with_conn() as conn:
        deleted = active_product_repo.delete_barcodes([barcode], conn=conn)
        if not deleted:
            return None
        flow_store.append_route_log(
            conn,
            barcode=barcode,
            event_type="OFFLINE",
            flow_status_after="OFFLINE",
                device_id="手动入站",
            note="删除入线状态",
            occurred_at=db.utc_now_iso(),
        )
        return {"barcode": barcode}


def delete_tray_flow(*, traycode: str) -> list[dict]:
    """结束整盘当前在制状态，保留流转快照、历史日志和测试报告。"""
    with with_conn() as conn:
        deleted = active_product_repo.delete_tray(traycode, conn=conn)
        for row in deleted:
            flow_store.append_route_log(
                conn,
                barcode=row["barcode"],
                event_type="OFFLINE",
                flow_status_after="OFFLINE",
                device_id="手动入站",
                note="删除载具入线状态",
                occurred_at=db.utc_now_iso(),
            )
        return deleted
