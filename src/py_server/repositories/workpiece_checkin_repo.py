"""产品进站校验的只读查询：新版字段。"""

from __future__ import annotations

import json

from sqlalchemy import select

from .. import engine as eg
from .base import Conn


def _row_dict(row) -> dict:
    """把 SQLAlchemy 行或适配后的 Row 统一转为 dict。"""
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    if mapping is not None:
        return dict(mapping)
    keys = getattr(row, "keys", None)
    if callable(keys):
        return {key: row[key] for key in keys()}
    return dict(row)


def find_active_product(conn: Conn, barcode: str) -> dict | None:
    """读取当前在制工件，并合并产品型号、工艺和当前工序快照。"""
    wp = conn.execute(select(eg.flow_workpieces).where(eg.flow_workpieces.c.barcode == barcode)).fetchone()
    if wp is None:
        return None
    wp_data = _row_dict(wp)
    active = conn.execute(
        select(eg.flow_active_products).where(eg.flow_active_products.c.workpiece_id == wp_data.get("id"))
    ).fetchone()
    if active is None:
        return None
    active_data = _row_dict(active)
    overview = conn.execute(
        select(eg.flow_product_overview).where(eg.flow_product_overview.c.workpiece_id == wp_data.get("id"))
    ).fetchone()
    overview_data = _row_dict(overview)
    return {
        **wp_data,
        **active_data,
        "componentcode": wp_data.get("product_model") or "",
        "process_code": overview_data.get("process_code") or "",
        "current_step": overview_data.get("current_step") or "",
        "traycode": active_data.get("tray_code") or "/",
        "tray_slot": active_data.get("tray_slot") or "",
    }


def find_product_model(conn: Conn, barcode: str) -> str:
    row = conn.execute(select(eg.flow_workpieces.c.product_model).where(eg.flow_workpieces.c.barcode == barcode)).fetchone()
    return str(row[0] or "") if row is not None else ""


def find_process_for_product(conn: Conn, componentcode: str) -> dict | None:
    product = conn.execute(
        select(eg.products).where(eg.products.c.product_model == componentcode, eg.products.c.enabled == 1)
    ).fetchone()
    product_data = _row_dict(product)
    if product is None or not product_data.get("default_process_code"):
        return None
    code = product_data["default_process_code"]
    row = conn.execute(select(eg.processes).where(eg.processes.c.process_code == code)).fetchone()
    return _row_dict(row) if row is not None else None


def find_process_route(conn: Conn, process_code: str, step_no: str) -> dict | None:
    row = conn.execute(
        select(eg.process_routes)
        .where(eg.process_routes.c.process_code == process_code, eg.process_routes.c.step_no == step_no)
    ).fetchone()
    if row is None:
        return None
    data = _row_dict(row)
    next_sequence = int(data.get("sequence_no") or 0) + 1
    next_row = conn.execute(
        select(eg.process_routes.c.step_no).where(
            eg.process_routes.c.process_code == process_code,
            eg.process_routes.c.sequence_no == next_sequence,
        )
    ).fetchone()
    data["success_next_step"] = str(next_row[0]) if next_row is not None else "END"
    data["fail_next_step"] = "LOCK"
    return data


def find_first_step(conn: Conn, process_code: str) -> str:
    """按 sequence_no 返回串行工艺路线的第一道工序。"""
    row = conn.execute(
        select(eg.process_routes.c.step_no)
        .where(eg.process_routes.c.process_code == process_code)
        .order_by(eg.process_routes.c.sequence_no, eg.process_routes.c.id)
        .limit(1)
    ).fetchone()
    return str(row[0]) if row is not None and row[0] is not None else ""


def _model_list(value: object) -> tuple[str, ...]:
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
        return tuple(str(item) for item in parsed) if isinstance(parsed, list) else ()
    except (TypeError, ValueError):
        return ()


def find_step_resource(conn: Conn, process_code: str, step_no: str) -> dict | None:
    route = conn.execute(
        select(eg.process_routes.c.id).where(
            eg.process_routes.c.process_code == process_code,
            eg.process_routes.c.step_no == step_no,
        )
    ).fetchone()
    if route is None:
        return None
    resource = conn.execute(
        select(eg.process_step_resources).where(eg.process_step_resources.c.route_step_id == int(route[0]))
    ).fetchone()
    if resource is None:
        return None
    data = _row_dict(resource)
    return {
        "device_model_set": _model_list(data.get("device_models_json")),
        "tray_model_set": _model_list(data.get("tray_models_json")),
        "needle_bed_model_set": _model_list(data.get("needle_bed_models_json")),
    }


def find_device(conn: Conn, station: str) -> dict | None:
    row = conn.execute(select(eg.devices).where(eg.devices.c.device_id == station)).fetchone()
    return _row_dict(row) if row is not None else None


def find_needle_bed(conn: Conn, fixturecode: str) -> dict | None:
    row = conn.execute(select(eg.needle_beds).where(eg.needle_beds.c.needle_bed_code == fixturecode)).fetchone()
    return _row_dict(row) if row is not None else None


def find_tray(conn: Conn, traycode: str) -> dict | None:
    row = conn.execute(select(eg.trays).where(eg.trays.c.traycode == traycode)).fetchone()
    return _row_dict(row) if row is not None else None


def upstream_devices(conn: Conn, componentcode: str, station: str) -> list[str]:
    from . import upstream_repo
    return upstream_repo.upstream_devices(conn, componentcode, station)


def has_trusted_pass(conn: Conn, *, barcode: str, device_id: str, componentcode: str) -> bool:
    from . import upstream_repo
    return upstream_repo.has_trusted_pass(conn, workpiece=barcode, device_id=device_id, product=componentcode)
