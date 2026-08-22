"""FastAPI 应用入口：uvicorn app.web.main:app"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import setup_logging
from app.repositories.audit import add_audit
from app.repositories.db import SessionLocal, init_db
from app.repositories.users import create_user, get_user_by_username
from app.web.api import audit as audit_api
from app.web.api import auth as auth_api
from app.web.api import chat as chat_api
from app.web.api import conversations as conv_api
from app.web.api import kb as kb_api

settings = get_settings()
logger = logging.getLogger("app.web")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    setup_logging()
    init_db()
    _bootstrap_admin()
    logger.info("PDC 智能中枢 Web 服务已启动")
    yield


def _bootstrap_admin() -> None:
    db = SessionLocal()
    try:
        if get_user_by_username(db, settings.admin_username) is None:
            create_user(db, settings.admin_username, settings.admin_password, role="admin")
            add_audit(db, username=settings.admin_username, action="auth.bootstrap", detail="默认管理员已创建")
            logger.info("已创建默认管理员 %s（请尽快修改密码）", settings.admin_username)
    finally:
        db.close()


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    app.state.limiter = auth_api.limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]

    @app.exception_handler(AppError)
    async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(Exception)
    async def unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("未处理异常: %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "服务器内部错误"}},
        )

    app.include_router(auth_api.router)
    app.include_router(chat_api.router)
    app.include_router(conv_api.router)
    app.include_router(kb_api.router)
    app.include_router(audit_api.router)

    static_dir = Path(__file__).parent / "static"
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
    return app


app = create_app()
