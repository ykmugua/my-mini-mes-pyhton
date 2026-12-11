"""主数据仓储：按新版 25 表结构读写并向 UI 返回旧字段名。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import delete, select

from .. import engine as eg
from .. import db
from .base import Conn, rows_to_dicts, with_conn, with_read_conn


def _dict(row) -> dict:
    """读取 SQLAlchemy Row 或适配 Row 的字段字典。"""
    if row is None:
        return {}
    mapping = getattr(row, "_mapping", None)
    if mapping is not None:
        return dict(mapping)
    keys = getattr(row, "keys", None)
    if callable(keys):
        return {key: row[key] for key in keys()}
    return dict(row)


def _json_list_to_csv(value: Any) -> str:
    """把新版 JSON 数组转成 UI 使用的逗号分隔文本。"""
    if not value:
        return ""
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError):
        parsed = value
    if isinstance(parsed, list):
        return ",".join(str(item) for item in parsed if str(item).strip())
    if isinstance(parsed, str) and parsed.strip() in {"[]", ""}:
        return ""
    return str(parsed)


def _normalize_json_list(value: Any) -> str:
    """把 JSON 数组或逗号文本统一存成新版表的 JSON 数组。"""
    if value is None:
        return "[]"
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return "[]"
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return json.dumps([str(item) for item in parsed if str(item).strip() and str(item).strip() != "[]"], ensure_ascii=False)
        except (TypeError, ValueError):
            pass
        values = [part.strip() for part in text.split(",") if part.strip()]
    elif isinstance(value, (list, tuple, set)):
        values = [str(item).strip() for item in value if str(item).strip()]
    else:
        values = [str(value)]
    return json.dumps(values, ensure_ascii=False)


def _first_present(row: dict, *keys: str, default: str = "") -> str:
    for key in keys:
        if key in row:
            value = row.get(key)
            return "" if value is None else str(value)
    return default


def _rows(conn: Conn, table, order_by=None) -> list[dict[str, Any]]:
    stmt = select(table)
    if "deleted" in table.c:
        stmt = stmt.where(table.c.deleted == 0)
    if order_by is not None:
        stmt = stmt.order_by(order_by)
    return rows_to_dicts(conn.execute(stmt).fetchall())


def _replace(conn: Conn, table, rows: list[dict], fields: list[str]) -> None:
    """整表保存：按业务键恢复/新增/更新，未出现的记录软删除。"""
    if not fields:
        return
    code_field = fields[0]
    kept: set[str] = set()
    for row in rows:
        code = str(row.get(code_field) or "").strip()
        if not code:
            continue
        kept.add(code)
        existing = conn.execute(
            select(table.c.id).where(table.c[code_field] == code)
        ).fetchone()
        payload = {key: row.get(key) for key in fields if key in row}
        payload["deleted"] = 0
        if existing is None:
            conn.execute(table.insert().values(**payload))
        else:
            conn.execute(table.update().where(table.c.id == existing["id"]).values(**payload))
    conn.execute(
        table.update()
        .where(table.c[code_field].notin_(kept))
        .values(deleted=1)
    )


def _bool_rows(rows: list[dict], key: str = "enabled") -> list[dict]:
    for row in rows:
        row[key] = bool(row.get(key))
    return rows


# --- steps ---
def list_steps(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_steps(c)
    rows = _rows(conn, eg.steps, eg.steps.c.id)
    rows = [row for row in rows if str(row.get("remark") or "") != "内置流转标记，不显示"]
    for row in rows:
        row["enabled"] = bool(row.get("enabled"))
    return rows


def replace_steps(conn: Conn, rows: list[dict]) -> None:
    _replace(conn, eg.steps, rows, ["step_no", "step_name", "enabled", "remark"])


def delete_step(conn: Conn, step_no: str | int) -> None:
    conn.execute(eg.steps.update().where(eg.steps.c.step_no == step_no).values(deleted=1))


# --- devices ---
def list_devices(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_devices(c)
    rows = _rows(conn, eg.devices, eg.devices.c.id)
    for row in rows:
        row["enabled"] = bool(row.get("enabled"))
        row["device_id"] = row.get("device_code") or ""
    return rows


def replace_devices(conn: Conn, rows: list[dict]) -> None:
    cleaned = []
    for row in rows:
        cleaned.append({
            "device_code": row.get("device_id") or row.get("device_code"),
            "device_name": row.get("device_name") or row.get("device_id") or row.get("device_code"),
            "device_model": row.get("device_model") or "",
            "enabled": int(bool(row.get("enabled", True))),
            "remark": row.get("remark") or "",
        })
    # 新版表启用外键；设备可能被程序/心跳/流转历史引用，按业务“停用旧设备”处理。
    keep = {str(row.get("device_code") or "") for row in cleaned}
    for existing in _rows(conn, eg.devices, eg.devices.c.id):
        if str(existing.get("device_code") or "") not in keep:
            conn.execute(eg.devices.update()
                         .where(eg.devices.c.device_code == existing["device_code"])
                         .values(enabled=0))
    for row in cleaned:
        exists = conn.execute(
            select(eg.devices.c.id).where(eg.devices.c.device_code == row["device_code"])
        ).fetchone()
        if exists is None:
            conn.execute(eg.devices.insert().values(**row))
        else:
            conn.execute(eg.devices.update()
                         .where(eg.devices.c.device_code == row["device_code"])
                         .values(**{k: v for k, v in row.items() if k != "device_code"}))


# --- trays ---
def list_trays(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_trays(c)
    return _bool_rows(_rows(conn, eg.trays, eg.trays.c.id))


def replace_trays(conn: Conn, rows: list[dict]) -> None:
    _replace(conn, eg.trays, rows, ["traycode", "tray_name", "tray_model", "capacity", "enabled", "remark"])


# --- needle_beds ---
def list_needle_beds(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_needle_beds(c)
    return _bool_rows(_rows(conn, eg.needle_beds, eg.needle_beds.c.id))


def replace_needle_beds(conn: Conn, rows: list[dict]) -> None:
    _replace(conn, eg.needle_beds, rows, [
        "needle_bed_code", "needle_bed_name", "needle_bed_number",
        "needle_bed_model", "unit_count", "enabled", "remark"
    ])


# --- programs/versions ---
def list_program_masters(conn: Conn | None = None) -> list[dict]:
    """列出程序主数据；不依赖是否已有版本，供程序注册页显示。"""
    if conn is None:
        with with_read_conn() as c:
            return list_program_masters(c)
    return _bool_rows(_rows(conn, eg.programs, eg.programs.c.id))

def list_programs(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_programs(c)
    programs = _rows(conn, eg.programs, eg.programs.c.id)
    versions = _rows(conn, eg.program_versions, eg.program_versions.c.id)
    result = []
    for program in programs:
        program_versions = [v for v in versions if str(v.get("program_id", "")) == str(program.get("id", ""))]
        if not program_versions:
            continue
        for version in program_versions:
            item = dict(program)
            item.update({
                "program_version": version.get("program_version", ""),
                "version_description": version.get("version_description", ""),
                "sha256": version.get("sha256", ""),
                "manifest_hash": version.get("manifest_hash", ""),
                "download_url": version.get("download_url", ""),
                "enabled": bool(program.get("enabled")),
                "version_id": version.get("id"),
            })
            result.append(item)
    return result


def find_program_business_id(conn: Conn, product: str) -> str | None:
    """按程序名或业务编号查找 program_code。"""
    row = conn.execute(
        select(eg.programs.c.program_code).where(
            (eg.programs.c.program_name == product) | (eg.programs.c.program_code == product)
        ).limit(1)
    ).fetchone()
    return None if row is None else str(row["program_code"])

def replace_programs(conn: Conn, rows: list[dict]) -> None:
    seen: set[str] = set()
    keep_versions: set[tuple[str, str]] = set()
    for row in rows:
        program_code = str(row.get("program_code") or "")
        if not program_code or program_code in seen:
            continue
        seen.add(program_code)
        exists = conn.execute(select(eg.programs.c.id).where(eg.programs.c.program_code == program_code)).fetchone()
        values = {
            "program_name": row.get("program_name") or program_code,
            "enabled": int(bool(row.get("enabled", True))),
            "remark": row.get("remark") or "",
            "deleted": 0,
        }
        if exists is None:
            conn.execute(eg.programs.insert().values(program_code=program_code, **values))
        else:
            conn.execute(eg.programs.update().where(eg.programs.c.program_code == program_code).values(**values))
        version = str(row.get("program_version") or "")
        if version:
            program_id = conn.execute(select(eg.programs.c.id).where(eg.programs.c.program_code == program_code)).scalar_one()
            keep_versions.add((int(program_id), version))
            version_exists = conn.execute(
                select(eg.program_versions.c.id).where(
                    eg.program_versions.c.program_id == program_id,
                    eg.program_versions.c.program_version == version,
                )
            ).fetchone()
            version_values = {
                "version_description": row.get("version_description") or "",
                "sha256": row.get("sha256") or "",
                "manifest_hash": row.get("manifest_hash") or "",
                "download_url": row.get("download_url") or "",
                "enabled": 1,
                "created_at": row.get("created_at") or db.utc_now_iso(),
                "deleted": 0,
            }
            if version_exists is None:
                conn.execute(eg.program_versions.insert().values(
                    program_id=program_id, program_version=version, **version_values
                ))
            else:
                conn.execute(eg.program_versions.update().where(
                    (eg.program_versions.c.program_id == program_id)
                    & (eg.program_versions.c.program_version == version)
                ).values(**version_values))
    for version_row in _rows(conn, eg.program_versions, eg.program_versions.c.id):
        key = (int(version_row.get("program_id") or 0), str(version_row.get("program_version") or ""))
        if key in keep_versions:
            continue
        conn.execute(eg.program_versions.update().where(eg.program_versions.c.id == version_row["id"]).values(deleted=1))
    for program_row in _rows(conn, eg.programs, eg.programs.c.id):
        program_code = str(program_row.get("program_code") or "")
        if program_code in seen:
            continue
        conn.execute(eg.programs.update().where(eg.programs.c.program_code == program_code).values(deleted=1))
        conn.execute(eg.program_versions.update().where(eg.program_versions.c.program_id == int(program_row["id"])).values(deleted=1))


def create_program_for_publish(conn: Conn, program_code: str, program_name: str) -> None:
    """发布程序时如程序业务编号不存在则补建程序主数据。"""
    row = conn.execute(
        select(eg.programs.c.id).where(eg.programs.c.program_code == program_code).limit(1)
    ).fetchone()
    if row is None:
        conn.execute(eg.programs.insert().values(
            program_code=program_code,
            program_name=program_name or program_code,
            enabled=1,
            remark="",
            deleted=0,
        ))


def find_program_by_code(conn: Conn, program_code: str) -> dict[str, Any] | None:
    """按程序号读取未删除的程序主数据。"""
    row = conn.execute(
        select(eg.programs).where(
            eg.programs.c.program_code == program_code,
            eg.programs.c.deleted == 0,
        ).limit(1)
    ).fetchone()
    return None if row is None else _dict(row)


def create_program_master(
    conn: Conn,
    program_code: str,
    program_name: str,
    *,
    enabled: bool = True,
    remark: str = "",
) -> None:
    """新增程序主数据。"""
    conn.execute(eg.programs.insert().values(
        program_code=program_code,
        program_name=program_name,
        enabled=1 if enabled else 0,
        remark=remark,
        deleted=0,
    ))

def upsert_program_version_for_publish(
    conn: Conn, program_code: str, program_version: str, *, sha256: str,
    manifest_hash: str, download_url: str, version_description: str = "",
    enabled: bool = True,
) -> None:
    """发布程序时写入或更新程序版本。"""
    program_id = conn.execute(
        select(eg.programs.c.id).where(eg.programs.c.program_code == program_code).limit(1)
    ).scalar_one()
    version_id = find_program_version_id(conn, int(program_id), program_version)
    values = {
        "sha256": sha256,
        "manifest_hash": manifest_hash,
        "download_url": download_url,
        "version_description": version_description,
        "enabled": 1 if enabled else 0,
    }
    if version_id is None:
        values["created_at"] = db.utc_now_iso()
        conn.execute(eg.program_versions.insert().values(
            program_id=int(program_id), program_version=program_version, **values
        ))
    else:
        conn.execute(eg.program_versions.update().where(
            eg.program_versions.c.id == version_id
        ).values(**values))

def find_program_version_id(conn: Conn, program_id: int, program_version: str) -> int | None:
    """查找程序版本代理键。"""
    row = conn.execute(
        select(eg.program_versions.c.id).where(
            eg.program_versions.c.program_id == program_id,
            eg.program_versions.c.program_version == program_version,
        ).limit(1)
    ).fetchone()
    return None if row is None else int(row["id"])

def list_program_versions_for_device(conn: Conn, product: str | None) -> list[dict]:
    """读取程序版本及程序名，供设备端程序查询使用。"""
    stmt = (
        select(
            eg.programs.c.program_code.label("program_code"),
            eg.programs.c.program_name.label("program_name"),
            eg.program_versions.c.program_version,
            eg.program_versions.c.sha256,
            eg.program_versions.c.manifest_hash,
            eg.program_versions.c.download_url,
        )
        .select_from(eg.program_versions)
        .join(eg.programs, eg.programs.c.id == eg.program_versions.c.program_id)
        .where(
            eg.programs.c.enabled == 1,
            eg.program_versions.c.enabled == 1,
            eg.programs.c.deleted == 0,
            eg.program_versions.c.deleted == 0,
        )
        .order_by(eg.program_versions.c.id.desc())
    )
    if product:
        stmt = stmt.where(eg.programs.c.program_name == product)
    rows = [_dict(row) for row in conn.execute(stmt).fetchall()]
    for row in rows:
        row["program_code"] = str(row.get("program_code") or row.get("program_id") or "")
    return rows

def list_program_versions(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_program_versions(c)
    stmt = (
        select(
            eg.program_versions,
            eg.programs.c.program_code.label("program_code"),
            eg.programs.c.program_name.label("program_name"),
        )
        .select_from(eg.program_versions)
        .join(eg.programs, eg.programs.c.id == eg.program_versions.c.program_id)
        .order_by(eg.program_versions.c.id.desc())
    )
    rows = []
    for row in conn.execute(stmt).fetchall():
        data = _dict(row)
        data.update({
            "program_id": int(data.get("program_id", 0)),
            "program_code": str(data.get("program_code") or ""),
            "program_name": str(data.get("program_name") or ""),
        })
        rows.append(data)
    return rows


def replace_program_versions(conn: Conn, rows: list[dict]) -> None:
    # 已由 replace_programs 统一维护，这里保留入口但不做破坏性删除。
    return


def list_program_history(program_name: str, conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_program_history(program_name, c)
    rows = list_programs(conn)
    return [row for row in rows if row.get("program_name") == program_name][::-1]


def delete_program_version(conn: Conn, program_code: int) -> dict | None:
    rows = list_programs(conn)
    target = next((row for row in rows if int(row.get("id") or 0) == int(program_code)), None)
    if target is None:
        return None
    return _disable_or_delete_program(conn, str(target.get("program_id") or ""))


def delete_program_version_by_version_id(conn: Conn, version_id: int) -> dict | None:
    """按程序版本主键停用或删除版本；被引用时只停用。"""
    row = conn.execute(
        select(eg.program_versions).where(eg.program_versions.c.id == version_id)
    ).fetchone()
    if row is None:
        return None
    data = _dict(row)
    if _version_is_referenced(conn, version_id):
        conn.execute(
            eg.program_versions.update()
            .where(eg.program_versions.c.id == version_id)
            .values(deleted=1)
        )
        return {"version_id": version_id, "disabled": True, "deleted": False}
    conn.execute(eg.program_versions.update().where(eg.program_versions.c.id == version_id).values(deleted=1))
    program_id = int(data.get("program_id") or 0)
    remaining = conn.execute(
        select(eg.program_versions.c.id).where(eg.program_versions.c.program_id == program_id).limit(1)
    ).fetchone()
    if remaining is None:
        conn.execute(eg.programs.update().where(eg.programs.c.program_code == program_code).values(deleted=1))
    return {"version_id": version_id, "disabled": False, "deleted": True}


def _version_is_referenced(conn: Conn, version_id: int) -> bool:
    # 测试报告仍通过代理键引用程序版本；工艺资源配置改为业务编号组合，不按代理键判断。
    return conn.execute(
        select(eg.test_records.c.id).where(eg.test_records.c.program_version_id == version_id).limit(1)
    ).fetchone() is not None


def _program_is_referenced(conn: Conn, program_id: int) -> bool:
    for version in _rows(conn, eg.program_versions, eg.program_versions.c.id):
        if int(version.get("program_id") or 0) == program_id and _version_is_referenced(conn, int(version["id"])):
            return True
    return False


def _disable_or_delete_program(conn: Conn, program_id: int) -> dict:
    """程序删除统一改为软删除，保留外键和历史引用。"""
    conn.execute(eg.programs.update().where(eg.programs.c.id == program_id).values(deleted=1))
    conn.execute(eg.program_versions.update().where(eg.program_versions.c.program_id == program_id).values(deleted=1))
    return {"program_id": program_id, "disabled": False, "deleted": True}


# --- processes/routes/resources/products ---

def _id_by_code(conn: Conn, table, code_col: str, code: str) -> int | None:
    if not code:
        return None
    row = conn.execute(select(table.c.id).where(table.c[code_col] == code)).fetchone()
    return int(row[0]) if row is not None else None

def list_products(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_products(c)
    rows = _rows(conn, eg.components, eg.components.c.id)
    return _bool_rows(rows)


def replace_products(conn: Conn, rows: list[dict]) -> None:
    keep = {str(row.get("component_code") or "") for row in rows}
    for row in rows:
        values = {
            "component_name": row.get("component_name") or row.get("component_code") or "",
            "remark": row.get("remark") or "",
            "enabled": int(bool(row.get("enabled", True))),
            "created_at": row.get("created_at") or db.utc_now_iso(),
            "updated_at": row.get("updated_at") or "",
            "deleted": 0,
        }
        exists = conn.execute(select(eg.components.c.id)
                              .where(eg.components.c.component_code == row.get("component_code"))
                              ).fetchone()
        if exists is None:
            conn.execute(eg.components.insert().values(component_code=row.get("component_code"), **values))
        else:
            conn.execute(eg.components.update()
                         .where(eg.components.c.component_code == row.get("component_code"))
                         .values(**values))
    conn.execute(
        eg.components.update()
        .where(eg.components.c.component_code.notin_(keep))
        .values(deleted=1)
    )


def list_processes(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_processes(c)
    rows = _rows(conn, eg.processes, eg.processes.c.id)
    for row in rows:
        row["component_no"] = str(row.get("component_no") or "")
    return _bool_rows(rows)


def replace_processes(conn: Conn, rows: list[dict]) -> None:
    keep = {str(row.get("process_code") or "") for row in rows}
    for row in rows:
        values = {
            "process_name": row.get("process_name") or row.get("process_code") or "",
            "component_no": row.get("component_no"),
            "enabled": int(bool(row.get("enabled", True))),
            "remark": row.get("remark") or "",
            "created_at": row.get("created_at") or db.utc_now_iso(),
            "updated_at": row.get("updated_at") or "",
            "deleted": 0,
        }
        exists = conn.execute(select(eg.processes.c.id)
                              .where(eg.processes.c.process_code == row.get("process_code"))
                              ).fetchone()
        if exists is None:
            conn.execute(eg.processes.insert().values(process_code=row.get("process_code"), **values))
        else:
            conn.execute(eg.processes.update()
                         .where(eg.processes.c.process_code == row.get("process_code"))
                         .values(**values))
    conn.execute(
        eg.processes.update()
        .where(eg.processes.c.process_code.notin_(keep))
        .values(deleted=1)
    )


def list_process_routes(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_process_routes(c)
    routes = _rows(conn, eg.process_routes, eg.process_routes.c.id)
    rows = []
    for route in routes:
        rows.append({
            "id": route["id"],
            "process_code": route["process_code"],
            "sequence_no": route["sequence_no"],
            "step_no": route["step_no"],
            "created_at": route.get("created_at") or db.utc_now_iso(),
        })
    return rows


def replace_process_routes(conn: Conn, rows: list[dict]) -> None:
    keep: set[tuple[str, str]] = set()
    for row in rows:
        sequence_no = int(row.get("sequence_no") or 0)
        if not sequence_no and str(row.get("step_no") or "").isdigit():
            sequence_no = int(row["step_no"])
        process_code = str(row.get("process_code") or "")
        step_no = str(row.get("step_no") or "")
        keep.add((process_code, step_no))
        existing = conn.execute(
            select(eg.process_routes.c.id).where(
                eg.process_routes.c.process_code == process_code,
                eg.process_routes.c.step_no == step_no,
            )
        ).fetchone()
        values = {
            "process_id": _id_by_code(conn, eg.processes, "process_code", process_code),
            "sequence_no": sequence_no,
            "step_id": _id_by_code(conn, eg.steps, "step_no", step_no),
            "created_at": row.get("created_at") or db.utc_now_iso(),
            "deleted": 0,
        }
        if existing is None:
            conn.execute(eg.process_routes.insert().values(
                process_code=process_code, step_no=step_no, **values
            ))
        else:
            conn.execute(eg.process_routes.update().where(eg.process_routes.c.id == existing["id"]).values(**values))
    for route in _rows(conn, eg.process_routes, eg.process_routes.c.id):
        key = (str(route.get("process_code") or ""), str(route.get("step_no") or ""))
        if key not in keep:
            conn.execute(eg.process_routes.update().where(eg.process_routes.c.id == route["id"]).values(deleted=1))


def list_process_step_resources(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_process_step_resources(c)
    resources = _rows(conn, eg.process_step_resources, eg.process_step_resources.c.id)
    routes = {row["id"]: row for row in _rows(conn, eg.process_routes)}
    rows = []
    for resource in resources:
        route = routes.get(resource.get("route_step_id"), {})
        rows.append({
            "id": resource["id"],
            "route_step_id": resource["route_step_id"],
            "process_code": route.get("process_code", ""),
            "step_no": route.get("step_no", ""),
            "program_code": resource.get("program_code") or "",
            "program_version": resource.get("program_version") or "",
            "program_plan_name": resource.get("program_plan_name") or "",
            "device_models": _json_list_to_csv(resource.get("device_models_json")),
            "device_models_json": resource.get("device_models_json") or "",
            "tray_models": _json_list_to_csv(resource.get("tray_models_json")),
            "tray_models_json": resource.get("tray_models_json") or "",
            "needle_bed_models": _json_list_to_csv(resource.get("needle_bed_models_json")),
            "needle_bed_models_json": resource.get("needle_bed_models_json") or "",
            "remark": resource.get("remark") or "",
        })
    return rows


def replace_process_step_resources(conn: Conn, rows: list[dict]) -> None:
    keep: set[int] = set()
    routes = {(row["process_code"], str(row["step_no"])): row["id"] for row in _rows(conn, eg.process_routes)}
    for row in rows:
        route_id = row.get("route_step_id") or routes.get((row.get("process_code"), str(row.get("step_no"))))
        if not route_id:
            continue
        keep.add(int(route_id))
        values = dict(
            route_step_id=int(route_id),
            program_code=str(row.get("program_code") or ""),
            program_version=str(row.get("program_version") or ""),
            program_plan_name=str(row.get("program_plan_name") or ""),
            device_models_json=_normalize_json_list(_first_present(row, "device_models_json", "device_models")),
            tray_models_json=_normalize_json_list(_first_present(row, "tray_models_json", "tray_models")),
            needle_bed_models_json=_normalize_json_list(_first_present(row, "needle_bed_models_json", "needle_bed_models")),
            remark=row.get("remark") or "",
        )
        existing = conn.execute(
            select(eg.process_step_resources.c.id)
            .where(eg.process_step_resources.c.route_step_id == int(route_id))
        ).fetchone()
        if existing is None:
            conn.execute(eg.process_step_resources.insert().values(**values, deleted=0))
        else:
            conn.execute(eg.process_step_resources.update().where(eg.process_step_resources.c.id == existing["id"]).values(**values, deleted=0))
    for resource in _rows(conn, eg.process_step_resources, eg.process_step_resources.c.id):
        if int(resource["route_step_id"]) not in keep:
            conn.execute(eg.process_step_resources.update().where(eg.process_step_resources.c.id == resource["id"]).values(deleted=1))

def snapshot(conn: Conn | None = None) -> dict:
    if conn is None:
        with with_read_conn() as c:
            return snapshot(c)
    return {
        "steps": list_steps(conn),
        "devices": list_devices(conn),
        "trays": list_trays(conn),
        "needle_beds": list_needle_beds(conn),
        "programs": list_program_masters(conn),
        "program_versions": list_program_versions(conn),
        "components": list_products(conn),
        "processes": list_processes(conn),
        "process_routes": list_process_routes(conn),
        "process_step_resources": list_process_step_resources(conn),
    }
