"""工位配方和手动入站用例。"""

from __future__ import annotations

from .. import constants, db
from ..application import station_workbench as _station_workbench_uc
from ..repositories import active_product_repo, master_data_repo
from ..repositories.base import Conn
from typing import Any, Iterable
from .common import ConflictError, NotFoundError, ValidationError, _clean_text, _read


def _split_csv(value: Any) -> list[str]:
    """执行 split_csv。"""
    return [item.strip() for item in str(value or "").split(",") if item.strip()]


def _route_sort_key(route: dict) -> tuple[int, int | str]:
    """执行 route_sort_key。"""
    sequence_no = route.get("sequence_no")
    if sequence_no not in (None, ""):
        try:
            return (0, int(sequence_no))
        except TypeError, ValueError:
            pass
    step_no = str(route.get("step_no") or "")
    return (0, int(step_no)) if step_no.isdigit() else (1, step_no)


def _next_step_after_route(routes: list[dict], step_no: str) -> str:
    """串行工艺路线：下一工序按顺序号推导，末道工序为 END。"""
    ordered = sorted(routes, key=_route_sort_key)
    for index, route in enumerate(ordered):
        if str(route.get("step_no")) == str(step_no):
            return (
                str(ordered[index + 1]["step_no"])
                if index + 1 < len(ordered)
                else "END"
            )
    return "END"


def _workbench_recipe(
    conn: Conn, component_code: str, process_code: str | None = None
) -> dict:
    """执行 workbench_recipe。"""
    product = next(
        (
            item
            for item in master_data_repo.list_products(conn)
            if str(item.get("component_code")) == component_code
        ),
        None,
    )
    if product is None:
        raise NotFoundError(f"产品型号 {component_code} 不存在")
    if not bool(product.get("enabled")):
        raise ValidationError(f"产品型号 {component_code} 已停用")

    processes = [
        item
        for item in master_data_repo.list_processes(conn)
        if str(item.get("component_no") or "") == component_code
        and bool(item.get("enabled"))
    ]
    if not processes:
        raise ValidationError(f"产品型号 {component_code} 未绑定启用工艺")
    process = None
    if process_code:
        process = next(
            (
                item
                for item in processes
                if str(item.get("process_code")) == str(process_code)
            ),
            None,
        )
        if process is None:
            raise ValidationError(
                f"工艺 {process_code} 不属于产品型号 {component_code} 或未启用"
            )
    elif len(processes) == 1:
        process = processes[0]
    else:
        codes = "、".join(str(item["process_code"]) for item in processes)
        raise ValidationError(
            f"产品型号 {component_code} 绑定多个启用工艺，请选择工艺：{codes}"
        )

    selected_process_code = str(process["process_code"])
    routes = sorted(
        [
            row
            for row in master_data_repo.list_process_routes(conn)
            if str(row.get("process_code")) == selected_process_code
        ],
        key=_route_sort_key,
    )
    if not routes:
        raise ValidationError(f"工艺 {selected_process_code} 未配置工序路线")

    resources = [
        row
        for row in master_data_repo.list_process_step_resources(conn)
        if str(row.get("process_code")) == selected_process_code
    ]
    tray_models_by_step: dict[str, list[str]] = {}
    for resource in resources:
        step_no = str(resource.get("step_no") or "")
        for model in _split_csv(resource.get("tray_models")):
            tray_models_by_step.setdefault(step_no, [])
            if model not in tray_models_by_step[step_no]:
                tray_models_by_step[step_no].append(model)
    tray_models: list[str] = []
    for resource in resources:
        for model in _split_csv(resource.get("tray_models")):
            if model not in tray_models:
                tray_models.append(model)
    step_names = {
        str(step["step_no"]): str(step.get("step_name") or "")
        for step in master_data_repo.list_steps(conn)
    }
    route_details = [
        {
            **route,
            "step_name": step_names.get(str(route.get("step_no")), ""),
            "tray_models": tray_models_by_step.get(str(route.get("step_no")), []),
        }
        for route in routes
    ]
    return {
        "product": product,
        "process": process,
        "routes": route_details,
        "steps": route_details,
        "tray_models": tray_models,
        "first_step": str(routes[0]["step_no"]),
        "first_success_next_step": str(
            routes[1]["step_no"] if len(routes) > 1 else "END"
        ),
    }


def workbench_recipe(component_code: str, process_code: str | None = None) -> dict:
    """按产品型号倒查启用工艺、路线和允许的载具型号。"""
    component_code = _clean_text(component_code, "产品型号")
    process_code = str(process_code).strip() if process_code else None
    with _read() as conn:
        return _workbench_recipe(conn, component_code, process_code)


def workbench_processes(component_code: str) -> list[dict]:
    """列出产品型号下已启用的工艺。"""
    component_code = _clean_text(component_code, "产品型号")
    with _read() as conn:
        product = next(
            (
                item
                for item in master_data_repo.list_products(conn)
                if str(item.get("component_code")) == component_code
            ),
            None,
        )
        if product is None:
            raise NotFoundError(f"产品型号 {component_code} 不存在")
        return [
            {
                "process_code": str(item.get("process_code") or ""),
                "process_name": str(item.get("process_name") or ""),
            }
            for item in master_data_repo.list_processes(conn)
            if str(item.get("component_no") or "") == component_code
            and bool(item.get("enabled"))
        ]


def manual_inbound(
    *,
    product: str,
    process_code: str | None,
    step_no: str,
    traycode: str | None,
    barcodes: Iterable[str],
    tray_slots: list[str] | None = None,
    operator: str,
) -> dict:
    """手动入站：产品、载具与载具载荷内的一批条码同时建档。"""
    product = _clean_text(product, "产品型号")
    process_code = str(process_code).strip() if process_code else None
    step_no = _clean_text(step_no, "工序")
    raw_traycode = "" if traycode is None else str(traycode).strip()
    no_tray = constants.is_missing_traycode(raw_traycode)
    traycode = constants.MISSING_TRAYCODE if no_tray else raw_traycode
    operator = _clean_text(operator, "操作员", max_len=64)
    cleaned_barcodes = [
        _clean_text(value, f"第 {index} 个条码")
        for index, value in enumerate(barcodes, start=1)
    ]
    raw_slots = list(tray_slots or [])
    slots = [
        _clean_text(value, f"第 {index} 个仓位")
        for index, value in enumerate(raw_slots, start=1)
    ]
    if not cleaned_barcodes:
        raise ValidationError("入站条码不能为空")
    folded = [code.casefold() for code in cleaned_barcodes]
    if len(set(folded)) != len(folded):
        raise ValidationError("入站条码不能重复")

    with _read() as conn:
        recipe = _workbench_recipe(conn, product, process_code)
        route = next(
            (item for item in recipe["steps"] if str(item.get("step_no")) == step_no),
            None,
        )
        if route is None:
            raise ValidationError(
                f"工序 {step_no} 不属于产品 {product} 的工艺 "
                f"{recipe['process']['process_code']}"
            )
        allowed_models = {model.casefold() for model in route["tray_models"]}
        if not allowed_models:
            if not no_tray:
                raise ValidationError(
                    f"产品 {product} 的工序 {step_no} 未配置载具，不能扫描载具"
                )
        else:
            if no_tray:
                raise ValidationError("该工序配置了载具型号，请扫描载具号")
            else:
                tray = next(
                    (
                        item
                        for item in master_data_repo.list_trays(conn)
                        if str(item.get("traycode")) == traycode
                    ),
                    None,
                )
                if tray is None:
                    raise NotFoundError(f"载具 {traycode} 不存在")
                if not bool(tray.get("enabled")):
                    raise ValidationError(f"载具 {traycode} 已停用")
                if str(tray.get("tray_model") or "").casefold() not in allowed_models:
                    raise ValidationError(
                        f"载具 {traycode} 的型号 {tray.get('tray_model')} 不符合"
                        f"产品 {product}、工序 {step_no} 的允许范围"
                    )
                capacity = int(tray.get("capacity") or 0)
                if capacity <= 0:
                    raise ValidationError(f"载具 {traycode} 未配置有效载荷数量")
                if len(cleaned_barcodes) > capacity:
                    raise ValidationError(
                        f"载具 {traycode} 最多可填写 {capacity} 个条码"
                    )
        # 工件主表可能由测试上报产生，不能作为“当前入站占用”的判定依据。

    for barcode in cleaned_barcodes:
        exists = active_product_repo.list_active(barcode=barcode)
        if exists and exists[0].get("traycode") == traycode:
            raise ConflictError(f"条码 {barcode} 已存在，不能重复入站")

    if not no_tray and not slots and active_product_repo.list_active(traycode=traycode):
        raise ConflictError(
            f"载具 {traycode} 当前已绑定产品，请先解除载具绑定或指定仓位"
        )
    if not no_tray and slots:
        occupied = {
            str(row.get("tray_slot") or "")
            for row in active_product_repo.list_active(traycode=traycode)
        }
        for slot in slots:
            if slot in occupied:
                raise ConflictError(f"载具 {traycode} 的仓位 {slot} 已占用")
    now = db.utc_now_iso()
    resolved_process_code = str(recipe["process"]["process_code"])
    rows = [
        {
            "barcode": barcode,
            "componentcode": product,
            "traycode": traycode,
            "board_status": "normal",
            "process_code": resolved_process_code,
            "tray_slot": (
                slots[position - 1] if position - 1 < len(slots) else str(position)
            ),
            "step_no": step_no,
            "next_step": _next_step_after_route(recipe["steps"], step_no),
            "device": "手动入站",
            "operator": operator,
            "note": "手动入站",
        }
        for position, barcode in enumerate(cleaned_barcodes, start=1)
    ]
    _station_workbench_uc.manual_inbound(rows=rows, now=now)
    return {
        "product": product,
        "traycode": constants.MISSING_TRAYCODE if no_tray else traycode,
        "process_code": resolved_process_code,
        "current_step": step_no,
        "next_step": _next_step_after_route(recipe["steps"], step_no),
        "count": len(cleaned_barcodes),
        "barcodes": cleaned_barcodes,
    }
