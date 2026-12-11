"""在制产品解绑、下线与终止用例。"""

from __future__ import annotations

from .. import db
from ..application import station_workbench as _station_workbench_uc
from ..repositories import active_product_repo, product_flow_store
from .common import NotFoundError, ValidationError, _clean_text


def unbind_tray(*, traycode: str, operator: str, confirmed: bool) -> dict:
    """解除托盘绑定并结束当前流转；保留产品流转历史，允许条码重新入站。"""
    traycode = _clean_text(traycode, "载具号")
    operator = _clean_text(operator, "操作员", max_len=64)
    if not confirmed:
        raise ValidationError("必须勾选确认后才能解绑托盘")
    active_rows = active_product_repo.list_active(traycode=traycode)
    if not active_rows:
        raise NotFoundError(f"载具 {traycode} 当前未绑定产品")
    affected = _station_workbench_uc.unbind_tray(
        traycode=traycode,
        operator=operator,
        now=db.utc_now_iso(),
    )
    if not affected:
        affected = active_rows
    return {
        "traycode": traycode,
        "count": len(affected),
        "barcodes": [str(item["barcode"]) for item in affected],
    }


def downline_workpiece(*, barcode: str, operator: str, confirmed: bool) -> dict:
    """工件下线：写流转历史，删除当前在制，不删除测试数据。"""
    barcode = _clean_text(barcode, "工件条码")
    operator = _clean_text(operator, "操作员", max_len=64)
    if not confirmed:
        raise ValidationError("必须勾选确认后才能执行工件下线")
    rows = active_product_repo.list_active(barcode=barcode)
    if not rows:
        raise NotFoundError(f"工件 {barcode} 当前不在制")
    affected = _station_workbench_uc.downline_workpiece(
        barcode=barcode,
        operator=operator,
        now=db.utc_now_iso(),
    )
    return {"barcode": barcode, "count": len(affected)}


def delete_product_flow(*, barcode: str) -> dict:
    """删除指定产品的当前在制状态；流转快照和历史日志保留。"""
    barcode = _clean_text(barcode, "产品条码")
    if product_flow_store.get_overview_by_barcode(barcode) is None:
        return {"barcode": barcode, "deleted": False}
    deleted = _station_workbench_uc.delete_product_flow(barcode=barcode)
    if deleted is None:
        return {"barcode": barcode, "deleted": False}
    return {"barcode": barcode}


def delete_tray_flow(*, traycode: str) -> dict:
    """删除指定托盘当前全部在制产品状态。"""
    traycode = _clean_text(traycode, "载具号")
    deleted = _station_workbench_uc.delete_tray_flow(traycode=traycode)
    if not deleted:
        raise NotFoundError(f"载具 {traycode} 当前没有在制产品")
    return {
        "traycode": traycode,
        "count": len(deleted),
        "barcodes": [str(item["barcode"]) for item in deleted],
    }


def repair_tray_operation_report_fields() -> dict:
    """新版设计不再维护兼容修复端点，保留幂等空响应避免旧页面调用失败。"""
    return {"repaired": 0, "purged_flow_events": 0}
