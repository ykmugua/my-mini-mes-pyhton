"""工位操作台用例：手动入站与托盘解绑。"""

from __future__ import annotations

from ..repositories import active_product_repo, product_flow_store, workpiece_repo
from ..repositories.base import with_product_flow_conn


def manual_inbound(
    *,
    rows: list[dict],
    now: str,
) -> None:
    """创建产品流转及工件主表记录。"""
    with with_product_flow_conn() as conn:
        for row in rows:
            workpiece_repo.insert_workpiece_ignore(
                conn,
                workpiece=str(row["barcode"]),
                product=str(row["componentcode"]),
                now=now,
            )
        product_flow_store.create_inbound(rows, changed_at=now, conn=conn)
        for row in rows:
            active_product_repo.upsert({
                **row,
                "current_step": row.get("step_no") or "",
                "updated_at": now,
            }, conn=conn)


def unbind_tray(*, traycode: str, operator: str, now: str) -> list[dict]:
    """解除托盘绑定并删除受影响产品的当前入线状态。"""
    with with_product_flow_conn() as conn:
        deleted = product_flow_store.close_tray_flow(
            traycode,
            device="托盘解绑",
            note=f"托盘解绑（操作员：{operator}）",
            changed_at=now,
            conn=conn,
        )
        active_product_repo.delete_tray(traycode, conn=conn)
        return deleted


def release_workpiece(*, barcode: str, operator: str, now: str) -> dict:
    """释放单个工件的当前载具占用，不影响同一载具上的其他工件。"""
    with with_product_flow_conn() as conn:
        active = active_product_repo.get_active(barcode, conn=conn)
        if active is None:
            return {"barcode": barcode, "released": False}
        product_flow_store.close_workpiece_flow(
            barcode,
            device="工件释放",
            note=f"工件释放（操作员：{operator}）",
            changed_at=now,
            conn=conn,
        )
        active_product_repo.delete_barcodes([barcode], conn=conn)
        return {"barcode": barcode, "released": True}


def downline_workpiece(*, barcode: str, operator: str, now: str) -> list[dict]:
    """无载具工件下线：写流转历史并删除当前在制记录。"""
    with with_product_flow_conn() as conn:
        product_flow_store.close_workpiece_flow(
            barcode,
            device="工件下线",
            note=f"工件下线（操作员：{operator}）",
            changed_at=now,
            conn=conn,
        )
        active_product_repo.delete_barcodes([barcode], conn=conn)
        return [{"barcode": barcode}]


def delete_product_flow(*, barcode: str) -> dict | None:
    """结束产品当前在制状态，保留 ProductFlow 和测试历史。"""
    deleted = product_flow_store.delete_product(barcode)
    if deleted is None:
        return None
    active_product_repo.delete_barcodes([barcode])
    return deleted


def delete_tray_flow(*, traycode: str) -> list[dict]:
    """结束整盘当前在制状态，保留 ProductFlow 和测试历史。"""
    deleted = product_flow_store.delete_tray(traycode)
    if not deleted:
        return deleted
    active_product_repo.delete_tray(traycode)
    return deleted
