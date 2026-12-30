import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from . import admin, ai, auth, model_settings, sharing, throttle, works, world
from .ai.index_worker import start_worker
from .db import engine
from .request_size import RequestSizeLimit


@asynccontextmanager
async def lifespan(_app):
    stop, thread = start_worker()
    try:
        yield
    finally:
        stop.set()
        if thread:
            thread.join(timeout=2)


app = FastAPI(
    title="Narrative Studio",
    version="0.5.4",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=lifespan,
)
app.add_middleware(RequestSizeLimit)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Never reflect passwords, manuscript text or arbitrary JSON in errors.
    return JSONResponse({"detail": "请求数据格式有误，请检查字段和长度"}, 422)


@app.middleware("http")
async def protect_requests(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("X-Studio") != "1":
        return JSONResponse({"detail": "缺少请求标识"}, 403)
    if request.method == "POST" and request.url.path in {
        "/api/auth/login",
        "/api/auth/register",
        "/api/setup/admin",
    }:
        address = request.client.host if request.client else "unknown"
        try:
            allowed = await run_in_threadpool(throttle.allow_auth_request, address)
        except SQLAlchemyError:
            return JSONResponse({"detail": "身份服务暂不可用"}, 503)
        if not allowed:
            return JSONResponse(
                {"detail": "请求过于频繁，请稍后重试"}, 429, headers={"Retry-After": "60"}
            )
    if request.url.path.startswith("/api/works/") and "/ai/" in request.url.path:
        try:
            values = await run_in_threadpool(model_settings.load)
        except (model_settings.SettingsUnavailable, SQLAlchemyError):
            return JSONResponse({"detail": "模型配置不可用，请联系管理员"}, 503)
        with model_settings.use(values):
            response = await call_next(request)
    else:
        response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "private, no-store"
    else:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; form-action 'self'"
        )
    return response


@app.get("/api/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1 FROM works LIMIT 1"))
            connection.execute(text("SELECT '[1]'::vector"))
    except SQLAlchemyError:
        return JSONResponse({"status": "unavailable"}, 503)
    return {"status": "ok", "version": app.version}


for module in (auth, admin, works, world, sharing, ai):
    app.include_router(module.router, prefix="/api")

static = Path(os.getenv("STUDIO_STATIC_DIR", Path(__file__).resolve().parents[2] / "frontend/dist"))
if static.is_dir():
    app.mount("/", StaticFiles(directory=static, html=True), name="studio")
