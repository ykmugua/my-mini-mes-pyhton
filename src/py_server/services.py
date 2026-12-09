"""业务服务层（兼容入口）。

所有 SQL 已迁移到 repositories/；可信判定与锁判定迁移到 domain/；
三个多步用例的事务编排迁移到 application/。本模块保留：
* 输入校验与清洗（保持原有错误文案）；
* 对外 API（tests/seed/router 仍可调用）；
* 单表简单 CRUD 的薄封装。
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any, Iterable

from . import config, constants, db, engine as eg
from .application import device_status as _device_status_uc
from .application import report_program_status as _report_program_status_uc
from .application import report_test_result as _report_test_result_uc
from .application import station_workbench as _station_workbench_uc
from .application import unlock_workpiece as _unlock_workpiece_uc
from .domain import ConflictError as DomainConflictError
from .domain import DomainError, InvariantViolation
from .domain.interlock.policy import InterlockDecision, InterlockPolicy, InterlockReason
from .domain.trust.binding import Binding
from .domain.trust.policy import ProgramTrustPolicy
from .domain.workpiece.model import Workpiece
from .repositories import (
    active_product_repo,
    binding_repo,
    device_heartbeat_repo,
    dashboard_repo,
    dashboard_statistics_repo,
    log_repo,
    master_data_repo,
    open_variable_repo,
    program_files,
    product_flow_store,
    station_repo,
    upstream_repo,
    product_query_repo,
    workpiece_repo,
)
from sqlalchemy import select
from .repositories.base import (
    Conn,
    with_conn,
    with_conn as _with_conn,
    with_read_conn,
    with_read_conn as _with_read,
    with_conn,
)


# -----------------------------------------------------------------------------
# 异常：ServiceError 继承 DomainError，保证 FastAPI 的异常处理器仍然生效
# -----------------------------------------------------------------------------
class ServiceError(DomainError):
    """业务异常基类，API 层据此返回 4xx。"""

    status_code = 400


class ValidationError(ServiceError):
    """ValidationError 类。"""

    status_code = 400


class NotFoundError(ServiceError):
    """NotFoundError 类。"""

    status_code = 404


class ConflictError(ServiceError):
    """ConflictError 类。"""

    status_code = 409


# -----------------------------------------------------------------------------
# 连接工具：services 内部统一使用 with_conn/with_read_conn
# -----------------------------------------------------------------------------
@contextmanager
def _read():
    """执行 read。"""
    with _with_read() as conn:
        yield conn


def device_enabled(device_id: str) -> dict:
    """查询设备开启状态；设备端只读取，不直接访问配置文件。"""
    device_id = _clean_text(device_id, "设备标识")
    from .repositories import dashboard_device_repo

    enabled = dashboard_device_repo.is_enabled(device_id)
    if enabled is None:
        raise NotFoundError(f"设备 {device_id} 不在设备配置中")
    return {"device_id": device_id, "enabled": enabled}


@contextmanager
def _tx():
    """执行 tx。"""
    with _with_conn() as conn:
        yield conn


# -----------------------------------------------------------------------------
# 输入清洗
# -----------------------------------------------------------------------------
def _clean_text(value: Any, field: str, *, max_len: int = 128) -> str:
    """执行 clean_text。"""
    text = "" if value is None else str(value).strip()
    if not text:
        raise ValidationError(f"{field}不能为空")
    if len(text) > max_len:
        raise ValidationError(f"{field}长度不能超过 {max_len} 个字符")
    return text


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _clean_sha256(value: Any, field: str = "SHA256") -> str:
    """执行 clean_sha256。"""
    text = "" if value is None else str(value).strip().lower()
    if not text:
        raise ValidationError(f"{field}不能为空")
    if not _SHA256_RE.match(text):
        raise ValidationError(f"{field} 应为 64 位十六进制字符串")
    return text


def _clean_url(value: Any) -> str:
    """执行 clean_url。"""
    text = _clean_text(value, "下载 URL", max_len=512)
    if not (
        text.startswith("http://")
        or text.startswith("https://")
        or text.startswith("/")
    ):
        raise ValidationError("下载 URL 需以 http://、https:// 或 / 开头")
    return text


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


# -----------------------------------------------------------------------------
# 程序下发
# -----------------------------------------------------------------------------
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
        exists = conn.execute(
            select(eg.programs.c.id).where(eg.programs.c.program_code == program_code).limit(1)
        ).fetchone()
        if exists is not None:
            raise ServiceError("程序号已存在")
        conn.execute(eg.programs.insert().values(
            program_code=program_code,
            program_name=program_name,
            enabled=1 if enabled else 0,
            remark=remark or "",
            deleted=0,
        ))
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
        program = conn.execute(
            select(eg.programs.c.id, eg.programs.c.program_name).where(
                eg.programs.c.program_code == program_code,
                eg.programs.c.deleted == 0,
            ).limit(1)
        ).fetchone()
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


# -----------------------------------------------------------------------------
# 程序可信性 & 工序锁
# -----------------------------------------------------------------------------
def _evaluate_trust(
    conn: Conn,
    device_id: str,
    product: str | None,
    reported_version=None,
    reported_sha256=None,
):
    """委托 application 的领域策略实现可信性判定。"""
    trusted, reason, binding = _report_test_result_uc.evaluate_trust(
        conn,
        device_id=device_id,
        product=product,
        reported_version=reported_version,
        reported_sha256=reported_sha256,
    )
    return trusted, reason, binding


def device_program_trust(device_id: str, product: str | None = None) -> dict:
    """执行 device_program_trust。"""
    with _read() as conn:
        trusted, reason, binding = _evaluate_trust(conn, device_id, product)
        return {
            "device_id": device_id,
            "product": binding["product"] if binding else (product or None),
            "trusted": trusted,
            "reason": reason,
            "binding_version": binding["program_version"] if binding else None,
        }


def _get_workpiece(conn: Conn, workpiece: str):
    """执行 get_workpiece。"""
    return workpiece_repo.get_workpiece(conn, workpiece)


def _workpiece_public(conn: Conn, workpiece: str) -> dict:
    """执行 workpiece_public。"""
    return workpiece_repo.public_workpiece(conn, workpiece)


def _upstream_devices(conn: Conn, product: str, device_id: str) -> list[str]:
    """执行 upstream_devices。"""
    return upstream_repo.upstream_devices(conn, product, device_id)


def _has_trusted_pass(conn: Conn, workpiece: str, device_id: str, product: str) -> bool:
    """执行 has_trusted_pass。"""
    return upstream_repo.has_trusted_pass(
        conn, workpiece=workpiece, device_id=device_id, product=product
    )


def _lock_workpiece(conn: Conn, workpiece, device_id, reason, now) -> None:
    """执行 lock_workpiece。"""
    workpiece_repo.lock_workpiece(
        conn, workpiece=workpiece, device_id=device_id, reason=reason, now=now
    )


def report_test_result(
    *,
    workpiece,
    device_id,
    test_item,
    result,
    measured_value=None,
    program_version=None,
    program_sha256=None,
    product=None,
    tested_at=None,
) -> dict:
    """上报test_result。"""
    workpiece = _clean_text(workpiece, "工件码", max_len=128)
    device_id = _clean_text(device_id, "设备 ID")
    test_item = _clean_text(test_item, "测试项", max_len=128)
    result = (result or "").strip().upper()
    if result not in ("PASS", "FAIL"):
        raise ValidationError("判定结果只能是 PASS 或 FAIL")
    measured_text = "" if measured_value is None else str(measured_value)
    server_now = db.utc_now()
    parsed_tested_at = db.parse_ts(tested_at) or server_now
    max_future = server_now + timedelta(seconds=config.max_future_skew_seconds())
    tested_at_adjusted = parsed_tested_at > max_future
    if tested_at_adjusted:
        parsed_tested_at = server_now
    tested_at_iso = db.to_iso(parsed_tested_at)
    now = db.utc_now_iso()

    try:
        return _report_test_result_uc.execute(
            workpiece=workpiece,
            device_id=device_id,
            test_item=test_item,
            result=result,
            measured_text=measured_text,
            tested_at_iso=tested_at_iso,
            now=now,
            parsed_tested_at=parsed_tested_at,
            tested_at_adjusted=tested_at_adjusted,
            product=product,
            program_version=program_version,
            program_sha256=program_sha256,
            ValidationError=ValidationError,
            ConflictError=ConflictError,
        )
    except DomainConflictError as exc:
        raise ConflictError(str(exc)) from exc
    except InvariantViolation as exc:
        raise ValidationError(str(exc)) from exc


def interlock_check(
    workpiece: str, device_id: str | None = None, product: str | None = None
) -> dict:
    """执行 interlock_check。"""
    workpiece = _clean_text(workpiece, "工件码", max_len=128)
    with _read() as conn:
        flow_conn = conn
        wp_row = _get_workpiece(flow_conn, workpiece)
        wp = Workpiece.from_row(wp_row) if wp_row else None
        from .repositories import flow_store

        last_unlock = flow_store.last_unlock(flow_conn, workpiece)
        if wp is not None and last_unlock:
            wp.manual_release_at = last_unlock["unlocked_at"]
            wp.unlock_by = last_unlock["operator"]
            wp.unlock_reason = last_unlock["reason"]
        device_id = (device_id or "").strip() or (
            (wp.current_device or "") if wp else ""
        )
        wp_product = (
            (wp_row.get("product") or wp_row.get("component_code")) if wp_row else None
        )
        resolved_product = _resolve_product(conn, device_id, product, wp_product)
        requested_product = str(product).strip() if product else ""
        product_mismatch = (
            f"工件 {workpiece} 属于产品 {wp_row['product']}，与请求产品 {requested_product} 不一致"
            if wp_row
            and wp_product
            and requested_product
            and requested_product != wp_product
            else ""
        )
        trusted, trust_reason, binding = _evaluate_trust(
            conn, device_id, resolved_product or None
        )
        if binding and not resolved_product:
            resolved_product = binding["product"]
        upstreams = _upstream_devices(conn, resolved_product, device_id)
        trusted_pass = tuple(
            up
            for up in upstreams
            if _has_trusted_pass(conn, workpiece, up, resolved_product)
        )
        from .domain.trust.verdict import TrustReason, TrustVerdict

        trust_verdict = TrustVerdict(
            trusted, TrustReason.OK if trusted else TrustReason.NO_REPORT
        )

        decision = InterlockPolicy.evaluate(
            workpiece=wp,
            device_id=device_id or None,
            product=resolved_product or None,
            trust=trust_verdict,
            upstreams=tuple(upstreams),
            trusted_pass_upstreams=trusted_pass,
            trust_detail=trust_reason,
            product_mismatch=product_mismatch,
        )
        base = {
            "workpiece": workpiece,
            "device_id": device_id or None,
            "product": resolved_product or None,
            "checked_at": db.utc_now_iso(),
            "status": wp_row["status"] if wp_row else "PENDING",
            "locked": bool(wp and wp.locked),
            "lock_reason": wp_row["lock_reason"] if wp_row else None,
            "upstream_required": upstreams,
        }
        result = {
            **base,
            "allowed": decision.allowed,
            "reason": decision.detail,
            "upstream_missing": list(decision.upstream_missing),
            "device_trusted": trusted,
            "manual_release": decision.manual_release,
        }
        # 文案兜底：保持旧接口对 allowed=True 的空 reason
        if decision.reason is InterlockReason.OK:
            result["reason"] = ""
        return result


def list_locked_workpieces() -> list[dict]:
    """列出工件锁与流转锁，并补充其在制上下文。"""
    locked = workpiece_repo.list_locked()
    workpieces_by_barcode = {str(item.get("workpiece") or ""): item for item in locked}
    active_by_barcode = {
        str(row.get("barcode") or ""): row for row in active_product_repo.list_active()
    }
    overview_by_barcode = {
        str(row.get("barcode") or ""): row for row in product_flow_store.list_overview()
    }
    barcodes = set(workpieces_by_barcode)
    barcodes.update(
        barcode
        for barcode, row in overview_by_barcode.items()
        if barcode and str(row.get("board_status") or "").lower() == "lock"
    )
    if not barcodes:
        return []
    result = []
    for barcode in sorted(barcodes):
        overview = overview_by_barcode.get(barcode, {})
        item = workpieces_by_barcode.get(barcode) or {
            "workpiece": barcode,
            "product": overview.get("componentcode") or "",
            "current_device": overview.get("last_report_device") or "",
            "status": "FAIL",
            "lock_reason": overview.get("last_report_note") or "流转状态锁定",
            "locked_at": overview.get("updated_at") or "",
        }
        active = active_by_barcode.get(barcode, {})
        traycode = str(active.get("traycode") or overview.get("traycode") or "/")
        result.append(
            {
                **item,
                "barcode": barcode,
                "componentcode": str(
                    active.get("componentcode")
                    or overview.get("componentcode")
                    or item.get("product")
                    or ""
                ),
                "process_code": str(
                    active.get("process_code") or overview.get("process_code") or ""
                ),
                "traycode": traycode or "/",
                "tray_slot": str(
                    active.get("tray_slot") or overview.get("tray_slot") or "/"
                ),
                "board_status": str(
                    active.get("board_status") or overview.get("board_status") or "lock"
                ),
                "current_step": str(
                    active.get("current_step") or overview.get("current_step") or ""
                ),
                "next_step": str(active.get("next_step") or ""),
                "last_report_device": str(
                    active.get("last_report_device")
                    or overview.get("last_report_device")
                    or item.get("current_device")
                    or ""
                ),
                "last_report_note": str(
                    active.get("last_report_note")
                    or overview.get("last_report_note")
                    or ""
                ),
                "updated_at": str(
                    active.get("updated_at") or overview.get("updated_at") or ""
                ),
                "active": bool(active),
            }
        )
    return result


def unlock_workpiece(
    workpiece, operator, reason, confirmed=False, target_step=None, note=None
) -> dict:
    """解锁workpiece。"""
    workpiece = _clean_text(workpiece, "工件码", max_len=128)
    operator = _clean_text(operator, "解锁人", max_len=64)
    reason = _clean_text(reason, "解锁原因", max_len=512)
    if not confirmed:
        raise ValidationError("必须勾选确认后才能解锁")
    now = db.utc_now_iso()
    with with_read_conn() as conn:
        wp_row = _get_workpiece(conn, workpiece)
    if wp_row is None:
        overview = product_flow_store.get_overview_by_barcode(workpiece)
        if overview is None:
            raise NotFoundError(f"工件 {workpiece} 不存在")
        if str(overview.get("board_status") or "").lower() != "lock":
            raise NotFoundError(f"工件 {workpiece} 当前未处于锁定状态")
        wp_row = {
            "workpiece": workpiece,
            "product": overview.get("componentcode") or None,
            "current_device": overview.get("last_report_device") or None,
            "status": "FAIL",
            "lock_reason": overview.get("last_report_note") or "流转状态锁定",
            "locked_at": overview.get("updated_at") or None,
            "lock_device": overview.get("last_report_device") or None,
        }
    try:
        return _unlock_workpiece_uc.execute(
            wp_row=wp_row,
            operator=operator,
            reason=reason,
            confirmed=confirmed,
            now=now,
            target_step=target_step,
            note=note,
        )
    except InvariantViolation as exc:
        raise ValidationError(str(exc)) from exc


def list_unlock_logs(limit: int = 50) -> list[dict]:
    """列出unlock_logs。"""
    return log_repo.list_unlock_logs(limit=limit)


def list_upstream_rules() -> list[dict]:
    """列出upstream_rules。"""
    return upstream_repo.list_rules()


def replace_upstream_rules(rows: Iterable[dict]) -> int:
    """替换upstream_rules。"""
    cleaned: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for index, raw in enumerate(rows, start=1):
        product = (
            "" if raw.get("product") is None else str(raw.get("product"))
        ).strip()
        device_id = _clean_text(raw.get("device_id"), f"第 {index} 行设备标识")
        upstream = _clean_text(raw.get("upstream_device_id"), f"第 {index} 行前道设备")
        if device_id == upstream:
            raise ValidationError(f"第 {index} 行：前道设备不能是设备自身")
        key = (product, device_id, upstream)
        if key in seen:
            raise ValidationError(f"第 {index} 行：配置重复")
        seen.add(key)
        cleaned.append(
            {"product": product, "device_id": device_id, "upstream_device_id": upstream}
        )
    with _tx() as conn:
        upstream_repo.replace_rules(conn, cleaned)
    return len(cleaned)


def list_devices() -> list[str]:
    """列出devices。"""
    return upstream_repo.list_devices()


def station_summary(device_id: str) -> dict | None:
    """按设备读取看板汇总；供 UI 通过 HTTP 获取。"""
    return station_repo.get_by_device(device_id)


def station_barcode_cards(device_id: str) -> list[dict]:
    """读取设备最新工件所在载具的全部在制工件，作为看板条码卡片。"""
    device_id = _clean_text(device_id, "设备标识")
    summary = station_repo.get_by_device(device_id)
    if not summary:
        return []
    latest_barcode = str(summary.get("barcode") or "").strip()
    if not latest_barcode or latest_barcode == "无条码":
        return []
    latest_active = active_product_repo.get_active(latest_barcode)
    rows: list[dict] = []
    traycode = str((latest_active or {}).get("traycode") or "").strip()
    if traycode and traycode != "/":
        rows = active_product_repo.list_active(traycode=traycode)
    if not rows:
        rows = [latest_active] if latest_active else [{
            "barcode": latest_barcode,
            "traycode": "/",
            "tray_slot": "",
            "board_status": "",
            "current_step": "",
        }]
    if all(str(row.get("barcode") or "") != latest_barcode for row in rows):
        rows.insert(0, {
            "barcode": latest_barcode,
            "traycode": traycode or "/",
            "tray_slot": "",
            "board_status": "",
            "current_step": "",
        })

    def _sort_key(row: dict) -> tuple[int, str]:
        raw_slot = str(row.get("tray_slot") or "")
        slot = int(raw_slot) if raw_slot.isdigit() else 10**9
        return slot, str(row.get("barcode") or "")

    return [
        {
            "barcode": str(row.get("barcode") or ""),
            "traycode": str(row.get("traycode") or "/"),
            "tray_slot": str(row.get("tray_slot") or ""),
            "board_status": str(row.get("board_status") or ""),
            "current_step": str(row.get("current_step") or ""),
        }
        for row in sorted(rows, key=_sort_key)
        if str(row.get("barcode") or "").strip()
    ]


def device_status(device_id: str) -> dict:
    """按设备读取看板卡片显示状态；UI 通过 HTTP 获取。"""
    device_id = _clean_text(device_id, "设备标识")
    enabled = bool(device_enabled(device_id)["enabled"])
    summary = station_repo.get_by_device(device_id)
    summary = dict(summary or {})
    summary.setdefault("device_id", device_id)
    status = _device_status_uc.resolve_display_status(summary=summary, enabled=enabled)
    from .repositories import runtime_state

    if runtime_state.testing_since(device_id) is not None:
        status["status"] = constants.DEVICE_STATUS_TESTING
        status["show_timer"] = True
    return status


def record_device_heartbeat(device_id: str) -> dict:
    """记录设备心跳。"""
    device_id = _clean_text(device_id, "设备标识")
    ts = device_heartbeat_repo.touch(device_id)
    return {"device_id": device_id, "last_seen_at": ts}


def record_test_start(*, device_id: str, workpiece: str | None = None) -> dict:
    """记录测试开始，将设备看板状态切换为测试中。"""
    device_id = _clean_text(device_id, "设备标识")
    from .repositories import runtime_state

    device_heartbeat_repo.touch(device_id)
    now_ts = runtime_state.mark_testing(device_id)
    return {
        "device_id": device_id,
        "workpiece": (workpiece or "").strip() or None,
        "status": "测试中",
        "status_since": now_ts,
    }


def station_fail_details(device_id: str, limit: int = 50) -> list[dict]:
    """按设备读取失败项明细；供 UI 通过 HTTP 获取。"""
    return station_repo.list_fail_details(device_id, limit=limit)


# -----------------------------------------------------------------------------
# 看板统计
# -----------------------------------------------------------------------------
def dashboard_snapshot(device_filter: str | None = None) -> dict:
    """执行 dashboard_snapshot。"""
    start, end = db.today_bounds_utc()
    device = (device_filter or "").strip() or None
    snap = dashboard_repo.snapshot(None, start=start, end=end, device=device)
    totals = snap["totals"]
    trusted = snap["trusted"]
    total = int(totals["total"])
    pass_count = int(totals["pass_count"])
    fail_count = int(totals["fail_count"])
    trusted_total = int(trusted["total"])
    trusted_pass = int(trusted["pass_count"])
    trusted_fail = int(trusted["fail_count"])
    tested = trusted_pass + trusted_fail
    by_device_rows: list[dict] = []
    for row in snap["by_device"]:
        passed = int(row["pass_count"] or 0)
        failed = int(row["fail_count"] or 0)
        count = passed + failed
        by_device_rows.append(
            {
                "device_id": row["device_id"],
                "total": count,
                "pass": passed,
                "fail": failed,
                "yield": (passed / count) if count else None,
            }
        )
    tz = config.timezone()
    now_local = db.utc_now().astimezone(tz)
    return {
        "date": db.format_time(now_local)[:10].replace("/", "/"),
        "window": snap["window"],
        "total": total,
        "pass": pass_count,
        "fail": fail_count,
        "trusted_total": trusted_total,
        "trusted_pass": trusted_pass,
        "trusted_fail": trusted_fail,
        "untrusted": int(snap["untrusted"]),
        "yield": (trusted_pass / tested) if tested else None,
        "by_device": by_device_rows,
        "fail_by_item": [
            {"label": row["label"], "count": int(row["count"])}
            for row in snap["fail_by_item"]
        ],
        "fail_by_device": [
            {"label": row["label"], "count": int(row["count"])}
            for row in snap["fail_by_device"]
        ],
        "latest": snap["latest"],
    }


def dashboard_statistics(
    *,
    monthly_start_year: int,
    monthly_end_year: int,
    daily_start_date: date,
    daily_end_date: date,
    hourly_date: date,
    process_code: str | None = None,
    component_code: str | None = None,
    step_no: str | None = None,
    device_code: str | None = None,
) -> dict:
    """读取监控统计页数据。"""
    try:
        return dashboard_statistics_repo.statistics_snapshot(
            monthly_start_year=monthly_start_year,
            monthly_end_year=monthly_end_year,
            daily_start_date=daily_start_date,
            daily_end_date=daily_end_date,
            hourly_date=hourly_date,
            process_code=(process_code or "").strip() or None,
            component_code=(component_code or "").strip() or None,
            step_no=(step_no or "").strip() or None,
            device_code=(device_code or "").strip() or None,
        )
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


def dashboard_statistics_options() -> dict:
    """读取统计页下拉筛选选项。"""
    return dashboard_statistics_repo.statistics_options()


# -----------------------------------------------------------------------------
# 开放性变量（新版：/api/open-variables/*，按 key1/key2/key3 存叶子）
# -----------------------------------------------------------------------------
def _variable_public(row: dict) -> dict:
    """兼容旧调用方的开放变量行格式。"""
    value = row.get("value")
    return {
        "name": row.get("name") or "",
        "type": "json",
        "value": value,
        "raw_value": row.get("raw_value") if "raw_value" in row else str(value),
        "last_device": "",
        "updated_at": row.get("updated_at") or "",
    }


def list_variables(prefix: str = "") -> list[dict]:
    """列出variables。"""
    return open_variable_repo.list_rows(prefix=prefix)


def get_variable(name: str, device_id: str | None = None) -> dict:
    """获取variable。"""
    data = open_variable_repo.load(prefix=name)
    if not data:
        raise NotFoundError(f"变量 {name} 不存在")
    value = data.get(name, data)
    return {"name": name, "type": "json", "value": value, "raw_value": str(value), "last_device": device_id or "", "updated_at": ""}


def add_variable(name: str, type_name: str, value: Any = None) -> dict:
    """执行 add_variable。"""
    from .open_variables import validate_path

    validate_path(name)
    return open_variable_repo.set_value(name, value)


def set_variable(name: str, value: Any, device_id: str) -> dict:
    """设置variable。"""
    return open_variable_repo.set_value(name, value)


def _validate_variable_name(name: str) -> str:
    """执行 validate_variable_name。"""
    name = "" if name is None else str(name).strip()
    if not name:
        raise ValidationError("变量名不能为空")
    if not _VARIABLE_NAME_RE.match(name):
        raise ValidationError(
            "变量名只能包含英文字母、数字、下划线、点和短横线，且以字母或下划线开头（长度 ≤ 64）"
        )
    return name


def delete_variable(name: str) -> dict:
    """删除variable。"""
    open_variable_repo.delete_path(name)
    return {"name": name, "deleted": True}


def rename_variable(old_name: str, new_name: str) -> dict:
    """执行 rename_variable。"""
    old_name = _clean_text(old_name, "原变量名", max_len=64)
    new_name = _validate_variable_name(new_name)
    if old_name == new_name:
        return get_variable(old_name)
    value = get_variable(old_name)["value"]
    open_variable_repo.set_value(new_name, value)
    open_variable_repo.delete_path(old_name)
    return get_variable(new_name)


def update_variable_def(name: str, *, type_name: str | None, value: Any) -> dict:
    """编辑变量定义：可改类型与初始值（value=None 表示保持当前值）。"""
    name = _clean_text(name, "变量名", max_len=64)
    return set_variable(name, value, "")


# -----------------------------------------------------------------------------
# 三层变量树（展示/编辑辅助；不改变底层扁平存储与设备 API）
# -----------------------------------------------------------------------------
def split_variable_name(name: str) -> tuple[str, str, str]:
    """把点分变量名拆成最多三段：第一层.第二层.第三层。

    不足三段时右侧补空串，保持兼容现有扁平变量（line_mode）与两段变量（line_2.ready-x）。
    超过三段时把第三段及之后合并为第三段，保证最多三层。
    """
    parts = str(name or "").split(".")
    if len(parts) > 3:
        parts = parts[:2] + [".".join(parts[2:])]
    parts += [""] * (3 - len(parts))
    return parts[0], parts[1], parts[2]


def variables_tree(variables: list[dict]) -> dict:
    """把扁平变量列表解析为最多三层的树：{"A": {"B": {"C": value}}}。"""
    tree: dict = {}
    for item in variables:
        path = str(item.get("name") or "").split(".")
        value = item.get("value")
        if not path or not path[0]:
            continue
        node = tree
        for part in path[:-1]:
            child = node.get(part)
            if not isinstance(child, dict):
                child = {}
                node[part] = child
            node = child
        node[path[-1]] = value
    return tree


def variables_tree_from_api(prefix: str = "") -> dict:
    """供 UI 树形接口调用：读取变量并组装成三层树。"""
    return open_variable_repo.load(prefix=prefix)


# -----------------------------------------------------------------------------
# 产品查询/追溯（只读；解绑复用 unlock_workpiece）
# -----------------------------------------------------------------------------
def query_workpieces(**kwargs) -> list[dict]:
    """查询workpieces。"""
    return product_query_repo.list_workpieces(**kwargs)


def workpiece_detail(workpiece: str) -> dict | None:
    """执行 workpiece_detail。"""
    return product_query_repo.get_workpiece(workpiece)


def workpiece_test_history(workpiece: str) -> list[dict]:
    """测试履历：优先 V1.3 整单（主子表），无则回退旧 test_results 单条。"""
    reports = product_query_repo.test_reports_history(workpiece)
    if reports:
        return reports
    return product_query_repo.test_history(workpiece)


def workpiece_unlock_history(workpiece: str) -> list[dict]:
    """执行 workpiece_unlock_history。"""
    return product_query_repo.unlock_history(workpiece)


def product_route_detail(component_code: str) -> dict:
    """执行 product_route_detail。"""
    return {
        "info": product_query_repo.product_info(component_code),
        "route": product_query_repo.product_route(component_code),
    }


def distinct_products() -> list[str]:
    """执行 distinct_products。"""
    return product_query_repo.distinct_products()


# -----------------------------------------------------------------------------
# 工位操作台：产品 -> 工艺 -> 载具 -> 条码入站
# -----------------------------------------------------------------------------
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
