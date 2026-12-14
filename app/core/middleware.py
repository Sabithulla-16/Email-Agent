"""Core FastAPI middlewares: Request ID, Security Headers, and Exception Formatting."""

import ipaddress
import time
import uuid
from collections.abc import Awaitable, Callable
from contextvars import ContextVar

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.metrics import get_metrics_registry

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="")


def get_current_request_id() -> str:
    """Retrieve current request ID from contextvar."""
    return request_id_ctx.get()


class RequestIDMiddleware(BaseHTTPMiddleware):
    """Assigns or propagates X-Request-ID on every request."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        structlog.contextvars.bind_contextvars(request_id=req_id)

        start_time = time.perf_counter()
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = req_id
            elapsed_s = time.perf_counter() - start_time
            duration_ms = round(elapsed_s * 1000, 2)
            response.headers["X-Response-Time"] = f"{duration_ms}ms"
            if get_settings().METRICS_ENABLED:
                route_obj = request.scope.get("route")
                route_template = getattr(route_obj, "path", "unmatched")
                get_metrics_registry().record_http(
                    request.method, str(route_template), response.status_code, elapsed_s
                )
            return response
        finally:
            structlog.contextvars.unbind_contextvars("request_id")
            request_id_ctx.reset(token)


def _is_https_request(request: Request, settings: Settings) -> bool:
    """Determine whether the request arrived over HTTPS (directly or via trusted proxy)."""
    if settings.ENVIRONMENT == "production":
        return True
    if request.url.scheme == "https":
        return True
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if proto != "https":
        return False
    peer_ip = request.client.host if request.client else ""
    try:
        peer_addr = ipaddress.ip_address(peer_ip)
    except ValueError:
        return False
    for raw_cidr in settings.TRUSTED_PROXY_IPS:
        try:
            if peer_addr in ipaddress.ip_network(raw_cidr.strip(), strict=False):
                return True
        except ValueError:
            continue
    return False


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Enforces standard HTTP security response headers."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("X-XSS-Protection", "1; mode=block")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )
        if _is_https_request(request, get_settings()):
            response.headers.setdefault(
                "Strict-Transport-Security",
                "max-age=31536000; includeSubDomains; preload",
            )
        content_type = response.headers.get("content-type", "")
        if "text/html" in content_type:
            response.headers.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; "
                "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                "font-src 'self' https://fonts.gstatic.com; "
                "img-src 'self' data:; "
                "object-src 'none'; base-uri 'self'; frame-ancestors 'none';",
            )
        return response


def setup_middleware(app: FastAPI, settings: Settings) -> None:
    """Register all middlewares on the application."""
    # GZip compression for low egress
    app.add_middleware(GZipMiddleware, minimum_size=500)
    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # Security headers
    app.add_middleware(SecurityHeadersMiddleware)
    # Request ID
    app.add_middleware(RequestIDMiddleware)


def register_exception_handlers(app: FastAPI) -> None:
    """Register uniform error handlers returning {code, message, request_id}."""

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        req_id = get_current_request_id() or request.headers.get("X-Request-ID", "unknown")
        content: dict[str, object] = {
            "code": exc.code,
            "message": exc.message,
            "request_id": req_id,
        }
        if exc.details:
            content["details"] = exc.details
        headers: dict[str, str] = {}
        if "retry_after" in exc.details:
            headers["Retry-After"] = str(exc.details["retry_after"])
        return JSONResponse(status_code=exc.status_code, content=content, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        req_id = get_current_request_id() or request.headers.get("X-Request-ID", "unknown")
        return JSONResponse(
            status_code=422,
            content={
                "code": "VALIDATION_ERROR",
                "message": "Request validation failed",
                "request_id": req_id,
                "details": {"errors": exc.errors()},
            },
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        req_id = get_current_request_id() or request.headers.get("X-Request-ID", "unknown")
        logger = structlog.get_logger("app.unhandled_exception")
        logger.exception("unhandled_server_error", exc_info=exc, path=request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "code": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected error occurred",
                "request_id": req_id,
            },
        )
