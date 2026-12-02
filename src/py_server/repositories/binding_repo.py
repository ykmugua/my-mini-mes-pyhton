"""程序绑定与日志仓储：新版表结构。"""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select

from .. import engine
from .base import Conn, dialect_insert, rows_to_dicts, with_conn, with_read_conn

pb = engine.program_bindings
pulls = engine.program_pull_logs
logs = engine.program_status_logs


def _row_dict(row: Any) -> dict:
    """把 SQLAlchemy 行或适配后的 Row 统一转为 dict。"""
    mapping = getattr(row, "_mapping", None)
    if mapping is not None:
        return dict(mapping)
    keys = getattr(row, "keys", None)
    if callable(keys):
        return {key: row[key] for key in keys()}
    return dict(row)


def _version_rows(conn: Conn) -> list[dict]:
    return rows_to_dicts(conn.execute(select(engine.program_versions)).fetchall())


def _binding_row(row: Any, versions: dict[int, dict]) -> dict:
    data = _row_dict(row)
    version = versions.get(int(data.get("program_version_id") or 0), {})
    return {
        **data,
        "product": data.get("product_model") or "",
        "componentcode": data.get("product_model") or "",
        "program_version": version.get("program_version") or "",
        "download_url": version.get("download_url") or "",
        "sha256": version.get("sha256") or "",
        "reported_at": "",
    }


def list_bindings(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_bindings(c)
    versions = {row["id"]: row for row in _version_rows(conn)}
    rows = conn.execute(select(pb).order_by(pb.c.id)).fetchall()
    return [_binding_row(row, versions) for row in rows]


def try_binding(conn: Conn, device_id: str, product: str | None) -> Any | None:
    rows = list_bindings(conn)
    if product:
        return next((row for row in rows if row.get("device_id") == device_id and row.get("product") == product), None)
    matched = [row for row in rows if row.get("device_id") == device_id]
    return matched[0] if len(matched) == 1 else None


def binding_count(conn: Conn, device_id: str) -> int:
    return sum(1 for row in list_bindings(conn) if row.get("device_id") == device_id)


def binding_products(conn: Conn, device_id: str) -> list[str]:
    return sorted({str(row.get("product") or "") for row in list_bindings(conn) if row.get("device_id") == device_id and row.get("product")})


def _version_id(conn: Conn, program_id: str, program_version: str) -> int | None:
    row = conn.execute(
        select(engine.program_versions.c.id).where(
            engine.program_versions.c.program_id == program_id,
            engine.program_versions.c.program_version == program_version,
        )
    ).fetchone()
    return int(row[0]) if row is not None else None


def upsert_binding(conn: Conn, row: dict, now: str) -> None:
    product_model = str(row.get("product_model") or row.get("product") or "")
    device_id = str(row.get("device_id") or "")
    program_id = str(row.get("program_id") or row.get("program_name") or product_model or row.get("device_id") or "")
    version = str(row.get("program_version") or "")
    if device_id:
        device_exists = conn.execute(
            select(engine.devices.c.id).where(engine.devices.c.device_id == device_id)
        ).fetchone()
        if device_exists is None:
            conn.execute(engine.devices.insert().values(
                device_id=device_id, device_name=device_id, device_model="",
                station_id=None, enabled=1, remark="",
            ))
    if product_model:
        product_exists = conn.execute(
            select(engine.products.c.id).where(engine.products.c.product_model == product_model)
        ).fetchone()
        if product_exists is None:
            conn.execute(engine.products.insert().values(
                product_model=product_model, product_name=product_model,
                default_process_code=None, remark="", enabled=1,
                created_at=now, updated_at=now,
            ))
    version_id = row.get("program_version_id") or _version_id(conn, program_id, version)
    if version_id is None:
        program_exists = conn.execute(
            select(engine.programs.c.id).where(engine.programs.c.program_id == program_id)
        ).fetchone()
        if program_exists is None:
            conn.execute(engine.programs.insert().values(
                program_id=program_id,
                program_name=row.get("program_name") or program_id,
                enabled=1,
                remark="",
            ))
        conn.execute(engine.program_versions.insert().values(
            program_id=program_id,
            program_version=version,
            version_description=row.get("version_description") or "",
            sha256=row.get("sha256") or "",
            download_url=row.get("download_url") or "",
            enabled=1,
            created_at=now,
        ))
        version_id = _version_id(conn, program_id, version)
    payload = {
        "device_id": row["device_id"],
        "product_model": product_model,
        "program_version_id": int(version_id),
        "updated_at": now,
    }
    stmt = dialect_insert(pb).values(**payload)
    stmt = stmt.on_conflict_do_update(
        index_elements=["device_id", "product_model"],
        set_={"program_version_id": stmt.excluded.program_version_id, "updated_at": stmt.excluded.updated_at},
    )
    conn.execute(stmt)


def replace_bindings(conn: Conn, cleaned: list[dict], now: str) -> None:
    for row in cleaned:
        upsert_binding(conn, row, now)
    keys = {(r.get("device_id"), r.get("product_model") or r.get("product")) for r in cleaned}
    for row in list_bindings(conn):
        if (row.get("device_id"), row.get("product")) not in keys:
            conn.execute(delete(pb).where(pb.c.id == row["id"]))


def mark_pulled(conn: Conn, binding_id: int, now: str) -> None:
    conn.execute(pb.update().where(pb.c.id == binding_id).values(updated_at=now))


def insert_pull_log(conn: Conn, row: dict) -> None:
    product = str(row.get("product_model") or row.get("product") or "UNKNOWN")
    version_id = row.get("program_version_id") or _version_id(conn, product, row.get("program_version") or "")
    if version_id is None:
        return
    conn.execute(pulls.insert().values(
        device_id=row.get("device_id"),
        product_model=product or None,
        program_version_id=version_id,
        sha256=row.get("sha256") or "",
        pulled_at=row.get("pulled_at") or "",
    ))


def update_reported_status(conn: Conn, binding_id: int, *, version, sha, reported_at, program_ok, now) -> None:
    conn.execute(pb.update().where(pb.c.id == binding_id).values(
        reported_version=version,
        reported_sha256=sha,
        program_ok=program_ok,
        updated_at=now,
    ))


def insert_status_log(conn: Conn, row: dict) -> None:
    device = str(row.get("device_id") or "")
    product = str(row.get("product_model") or row.get("product") or "UNKNOWN")
    if device and not conn.execute(select(engine.devices.c.id).where(engine.devices.c.device_id == device)).fetchone():
        conn.execute(engine.devices.insert().values(
            device_id=device, device_name=device, device_model="",
            station_id=None, enabled=1, remark="",
        ))
    if product and not conn.execute(select(engine.products.c.id).where(engine.products.c.product_model == product)).fetchone():
        conn.execute(engine.products.insert().values(
            product_model=product, product_name=product,
            default_process_code=None, remark="", enabled=1,
            created_at=row.get("reported_at") or "", updated_at=row.get("reported_at") or "",
        ))
    conn.execute(logs.insert().values(
        device_id=device or None,
        product_model=product or None,
        reported_version=row.get("reported_version"),
        reported_sha256=row.get("reported_sha256"),
        sha256_ok=row.get("sha256_ok"),
        trusted=row.get("trusted"),
        reason=row.get("reason"),
        reported_at=row.get("reported_at") or "",
    ))


def program_drift(conn: Conn | None = None) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return program_drift(c)
    rows = list_bindings(conn)
    result = []
    for row in rows:
        version = str(row.get("reported_version") or "")
        sha = str(row.get("reported_sha256") or "")
        reason = []
        if row.get("program_ok") == 0:
            reason.append("设备最近一次程序校验失败")
        if version and version != row.get("program_version"):
            reason.append(f"程序版本 {version} 与绑定版本 {row.get('program_version')} 不一致")
        if sha and version and sha.lower() != str(row.get("sha256") or "").lower():
            reason.append("程序校验和与绑定不一致")
        if reason:
            result.append({**row, "drift_reason": "；".join(reason)})
    return result


def list_pull_logs(conn: Conn | None = None, limit: int = 50) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_pull_logs(c, limit)
    versions = {row["id"]: row for row in _version_rows(conn)}
    rows = conn.execute(select(pulls).order_by(pulls.c.id.desc()).limit(limit)).fetchall()
    result = []
    for row in rows:
        data = _row_dict(row)
        version = versions.get(int(data.get("program_version_id") or 0), {})
        result.append({**data, "product": data.get("product_model") or "", "program_version": version.get("program_version") or ""})
    return result


def list_status_logs(conn: Conn | None = None, limit: int = 50) -> list[dict]:
    if conn is None:
        with with_read_conn() as c:
            return list_status_logs(c, limit)
    rows = conn.execute(select(logs).order_by(logs.c.id.desc()).limit(limit)).fetchall()
    return [{**_row_dict(row), "product": _row_dict(row).get("product_model") or ""} for row in rows]


