"""FastAPI 应用实例：异常处理、静态目录挂载、路由注册。"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .. import config, db
from .routers.common import interlock
from .routers.device import control, program, test_result, workpiece_check_in
from .routers.device import open_variables
from .routers.ui import dashboard, dashboard_devices, master_data, product_query, users
from ..services.common import ServiceError


@asynccontextmanager
async def lifespan(_: FastAPI):
    """执行 lifespan。"""
    db.init_db()
    config.program_dir()
    yield


app = FastAPI(
    title="旁路式小型 MES · 设备接口",
    version="0.1.0",
    description="设备乙方内部使用：程序下发、测试结果上报、工序锁、开放变量。",
    lifespan=lifespan,
    docs_url=None,
)

app.mount("/static/swagger", StaticFiles(directory=config.swagger_static_dir()), name="swagger_static")


@app.get("/docs", include_in_schema=False)
def swagger_docs():
    """本地 Swagger UI；JS/CSS/favicon 均由本服务提供，不依赖外网 CDN。"""
    return get_swagger_ui_html(
        openapi_url=app.openapi_url,
        title=f"{app.title} - Swagger UI",
        swagger_js_url="/static/swagger/swagger-ui-bundle.js",
        swagger_css_url="/static/swagger/swagger-ui.css",
        swagger_favicon_url="/static/swagger/favicon.png",
    )


@app.exception_handler(ServiceError)
async def service_error_handler(_: Request, exc: ServiceError) -> JSONResponse:
    """执行 service_error_handler。"""
    return JSONResponse(status_code=exc.status_code, content={"detail": str(exc)})


# 设备接口
app.include_router(control.router)
app.include_router(program.router)
app.include_router(test_result.router)
app.include_router(workpiece_check_in.router)
# 共同接口
app.include_router(interlock.router)
app.include_router(open_variables.router)
# UI 接口
app.include_router(dashboard.router)
app.include_router(dashboard_devices.router)
app.include_router(master_data.router)
app.include_router(product_query.router)
app.include_router(users.router)
