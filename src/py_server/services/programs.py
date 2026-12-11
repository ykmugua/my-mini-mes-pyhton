"""程序主数据、版本发布与设备程序可信性查询。"""

from __future__ import annotations

from .. import db
from ..application import report_program_status as _report_program_status_uc
from ..repositories import binding_repo, master_data_repo, program_files
from ..repositories.base import Conn
from typing import Iterable
from .common import NotFoundError, ServiceError, ValidationError, _clean_sha256, _clean_text, _clean_url, _read, _tx


def _try_binding(conn: Conn, device_id: str, product: str | None):
    """执行 try_binding。"""
    return binding_repo.try_binding(conn, device_id, product)


def _binding_count(conn: Conn, device_id: str) -> int:
    """执行 binding_count。"""
    return binding_repo.binding_count(conn, device_id)


def _binding_or_404(conn: Conn, device_id: str, product: str | None):
    """执行 binding_or_404。"""
    binding = _try_binding(conn, device_id, product)
    if binding is None:
        if not product and _binding_count(conn, device_id) > 1:
            raise ValidationError(f"设备 {device_id} 绑定了多个产品，请指定 product")
        suffix = f"、产品 {product}" if product else ""
        raise NotFoundError(f"设备 {device_id}{suffix} 未配置程序绑定")
    return binding


def _resolve_product(
    conn: Conn, device_id: str, product: str | None, workpiece_product: str | None
) -> str:
    """执行 resolve_product。"""
    if workpiece_product:
        return str(workpiece_product).strip()
    if product:
        return str(product).strip()
    products = binding_repo.binding_products(conn, device_id)
    return products[0] if len(products) == 1 else ""


def list_bindings() -> list[dict]:
    """列出bindings。"""
    return binding_repo.list_bindings()


def replace_bindings(rows: Iterable[dict]) -> int:
    """替换bindings。"""
    cleaned: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for index, raw in enumerate(rows, start=1):
        device_id = _clean_text(raw.get("device_id"), f"第 {index} 行设备标识")
        product = _clean_text(raw.get("product"), f"第 {index} 行产品型号")
        version = _clean_text(
            raw.get("program_version"), f"第 {index} 行程序版本", max_len=64
        )
        download_url = _clean_url(raw.get("download_url"))
        sha256 = _clean_sha256(raw.get("sha256"), f"第 {index} 行 SHA256")
        key = (device_id, product)
        if key in seen:
            raise ValidationError(
                f"第 {index} 行：设备 {device_id} + 产品 {product} 重复"
            )
        seen.add(key)
        cleaned.append(
            {
                "device_id": device_id,
                "component_code": product,
                "program_code": product,
                "product": product,
                "program_version": version,
                "download_url": download_url,
                "sha256": sha256,
            }
        )
    with _tx() as conn:
        binding_repo.replace_bindings(conn, cleaned, db.utc_now_iso())
    return len(cleaned)


def upsert_binding(device_id, product, program_version, download_url, sha256) -> dict:
    """新版设计不保存程序绑定，返回兼容记录。"""
    return {
        "device_id": device_id,
        "product": product,
        "program_version": program_version,
        "download_url": download_url,
        "sha256": sha256,
        "updated_at": db.utc_now_iso(),
    }


def create_program(program_code, program_name, enabled=True, remark="") -> dict:
    """新增程序主数据，不创建程序版本。"""
    program_code = _clean_text(program_code, "程序号").strip()
    program_name = _clean_text(program_name, "程序名").strip()
    if not program_code:
        raise ServiceError("程序号不能为空")
    if not program_name:
        raise ServiceError("程序名不能为空")
    with _tx() as conn:
        if master_data_repo.find_program_by_code(conn, program_code) is not None:
            raise ServiceError("程序号已存在")
        master_data_repo.create_program_master(
            conn,
            program_code,
            program_name,
            enabled=enabled,
            remark=remark or "",
        )
    return {"program_code": program_code, "program_name": program_name}


def publish_program_file(
    program_code, program_version, filename, content,
    manifest_hash, version_description="", enabled=True,
) -> dict:
    """保存程序压缩包，并把压缩包 SHA256 / manifestHash 写入已有程序的版本。"""
    program_code = _clean_text(program_code, "程序号").strip()
    program_version = _clean_text(program_version, "程序版本").strip()
    if not program_code:
        raise ServiceError("程序号不能为空")
    if not program_version:
        raise ServiceError("程序版本不能为空")
    manifest_hash = _clean_text(manifest_hash, "manifestHash").strip().upper()
    if not manifest_hash:
        raise ServiceError("manifestHash 不能为空")
    with _read() as conn:
        program = master_data_repo.find_program_by_code(conn, program_code)
    if program is None:
        raise ServiceError("程序号不存在")
    program_name = program["program_name"]
    saved = program_files.save_program_file(
        program_code=program_code,
        program_name=program_name,
        program_version=program_version,
        filename=filename,
        content=content,
    )
    with _tx() as conn:
        master_data_repo.upsert_program_version_for_publish(
            conn, program_code, program_version,
            sha256=saved["sha256"],
            manifest_hash=manifest_hash,
            download_url=saved["url"],
            version_description=version_description or "",
            enabled=enabled,
        )
    return {
        "program_code": program_code,
        "program_name": program_name,
        "program_version": program_version,
        "stored_path": saved["stored_path"],
        "url": saved["url"],
        "sha256": saved["sha256"],
        "manifest_hash": manifest_hash,
    }


def record_program_pull(device_id: str, product: str | None) -> dict:
    """兼容旧调用：返回当前程序信息。"""
    return get_program_for_device(device_id, product)


def get_program_for_device(device_id: str, product: str | None) -> dict:
    """读取当前启用的程序版本；设备端用 manifestHash 判断是否需要更新。"""
    device_id = _clean_text(device_id, "设备标识")
    with _read() as conn:
        rows = master_data_repo.list_program_versions_for_device(conn, product)
    if not rows:
        return {
            "device_id": device_id,
            "product": product or "",
            "program_version": "",
            "sha256": "",
            "manifest_hash": "",
            "download_url": "",
        }
    row = rows[0]
    download_url = row.get("download_url") or ""
    return {
        "device_id": device_id,
        "product": product or row.get("program_name") or "",
        "program_version": row.get("program_version") or "",
        "sha256": row.get("sha256") or "",
        "manifest_hash": row.get("manifest_hash") or "",
        "download_url": download_url,
    }


def report_program_status(
    device_id, product, reported_version, reported_manifest_hash=None, sha256_ok=None
) -> dict:
    """上报program_status。"""
    device_id = _clean_text(device_id, "设备标识")
    version = (reported_version or "").strip()
    manifest_hash = (reported_manifest_hash or "").strip().upper()
    now = db.utc_now_iso()
    with _read() as conn:
        binding = _try_binding(conn, device_id, product)
        count = _binding_count(conn, device_id)
    trusted, reasons, resolved_product = (
        _report_program_status_uc.evaluate_program_status(
            binding=binding,
            binding_count=count,
            product=product,
            reported_version=reported_version,
            reported_manifest_hash=manifest_hash,
            sha256_ok=sha256_ok,
        )
    )
    return _report_program_status_uc.execute(
        device_id=device_id,
        product=product,
        reported_version=reported_version,
        reported_manifest_hash=manifest_hash,
        sha256_ok=sha256_ok,
        binding=binding,
        binding_count=count,
        reasons=reasons,
        trusted=trusted,
        resolved_product=resolved_product,
        version=version,
        manifest_hash=manifest_hash,
        now=now,
    )


def program_drift() -> list[dict]:
    """执行 program_drift。"""
    rows = binding_repo.program_drift()
    drifts: list[dict] = []
    for row in rows:
        item = dict(row)
        reasons: list[str] = []
        if not item["reported_version"]:
            reasons.append("设备未上报程序版本")
        elif item["reported_version"] != item["program_version"]:
            reasons.append(
                f"版本 {item['reported_version']} ≠ 绑定 {item['program_version']}"
            )
        if (
            item["reported_sha256"]
            and item["reported_sha256"].lower() != item["sha256"].lower()
        ):
            reasons.append("校验和不一致")
        if item["program_ok"] == 0:
            reasons.append("设备自检校验失败")
        item["drift_reason"] = "；".join(reasons) or "设备上报异常"
        drifts.append(item)
    return drifts


def list_program_pulls(limit: int = 50) -> list[dict]:
    """列出program_pulls。"""
    return binding_repo.list_pull_logs(limit=limit)


def list_program_status_logs(limit: int = 50) -> list[dict]:
    """列出program_status_logs。"""
    return binding_repo.list_status_logs(limit=limit)
