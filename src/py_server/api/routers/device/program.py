"""程序下发 / 可信性路由。"""

from __future__ import annotations

from fastapi import APIRouter, File, Form, Query, UploadFile

from .... import config, db
from ....services import programs as services
from ....repositories.program_files import resolve_download
from ...schemas import BindingsIn, ProgramStatusIn
from fastapi.responses import FileResponse

router = APIRouter(tags=["program"])


@router.get("/health")
def health() -> dict:
    """执行 health。"""
    return {"status": "ok", "time": db.utc_now_iso(), "database": str(config.db_path())}


@router.get("/programs/{filename}")
def download_program_file(filename: str) -> FileResponse:
    """执行 download_program_file。"""
    target = resolve_download(filename)
    if target is None:
        from ....services.common import NotFoundError

        raise NotFoundError("程序文件不存在")
    return FileResponse(target, filename=target.name)


@router.get("/api/program")
def get_program(
    device_id: str = Query(..., min_length=1),
    product: str | None = Query(default=None),
) -> dict:
    """返回设备当前可用程序信息。"""
    info = services.get_program_for_device(device_id, product)
    return {
        "device_id": device_id,
        "product": info.get("product") or "",
        "program_version": info.get("program_version") or "",
        "download_url": info.get("download_url") or "",
        "sha256": info.get("sha256") or "",
        "manifest_hash": info.get("manifest_hash") or "",
        "last_pull_at": db.utc_now_iso(),
        "server_time": db.utc_now_iso(),
    }


@router.post("/api/program/status")
def post_program_status(payload: ProgramStatusIn) -> dict:
    """新版设计不保存程序状态上报；仅返回兼容的成功响应。"""
    return services.report_program_status(
        device_id=payload.device_id,
        product=payload.product,
        reported_version=payload.program_version,
        reported_manifest_hash=payload.manifest_hash,
        sha256_ok=payload.sha256_ok,
    )


# --- UI 只读/配置接口 ---
@router.get("/api/ui/bindings")
def ui_list_bindings() -> list[dict]:
    """执行 ui_list_bindings。"""
    return services.list_bindings()


@router.post("/api/ui/bindings")
def ui_replace_bindings(payload: BindingsIn) -> dict:
    """执行 ui_replace_bindings。"""
    return {"count": services.replace_bindings(payload.rows)}


@router.get("/api/ui/program/drift")
def ui_program_drift() -> list[dict]:
    """执行 ui_program_drift。"""
    return services.program_drift()


@router.get("/api/ui/program/pulls")
def ui_program_pulls(limit: int = 30) -> list[dict]:
    """执行 ui_program_pulls。"""
    return services.list_program_pulls(limit)


@router.get("/api/ui/program/status-logs")
def ui_program_status_logs(limit: int = 30) -> list[dict]:
    """执行 ui_program_status_logs。"""
    return services.list_program_status_logs(limit)


@router.post("/api/ui/programs")
def ui_create_program(
    program_code: str = Form(..., min_length=1),
    program_name: str = Form(..., min_length=1),
    enabled: bool = Form(True),
    remark: str = Form(""),
) -> dict:
    """新增程序主数据。"""
    return services.create_program(
        program_code=program_code,
        program_name=program_name,
        enabled=enabled,
        remark=remark,
    )


@router.post("/api/ui/program-versions")
async def ui_create_program_version(
    program_code: str = Form(..., min_length=1),
    program_version: str = Form(..., min_length=1),
    manifest_hash: str = Form(..., min_length=1),
    version_description: str = Form(""),
    enabled: bool = Form(True),
    file: UploadFile = File(...),
) -> dict:
    """新增程序版本：保存压缩包并写入程序版本。"""
    content = await file.read()
    return services.publish_program_file(
        program_code=program_code,
        program_version=program_version,
        manifest_hash=manifest_hash,
        version_description=version_description,
        enabled=enabled,
        filename=file.filename or "program.bin",
        content=content,
    )
