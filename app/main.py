"""FastAPI Application Entrypoint."""

import asyncio
import hmac
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

import sentry_sdk
from fastapi import FastAPI, Header, Response, status
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings, validate_startup_config
from app.core.logging import get_logger, setup_logging
from app.core.metrics import get_metrics_registry
from app.core.middleware import register_exception_handlers, setup_middleware
from app.core.sentry_scrubber import sentry_before_send
from app.db.client import check_supabase_health, close_supabase, init_supabase
from app.queue.redis import check_redis_health, close_redis, get_redis, init_arq_pool, init_redis
from app.services.scheduler_runner import run_direct_sync_cycle
from app.services.telegram_client import TelegramClient
from app.web_pages import render_home_page, render_privacy_page, render_terms_page

STATIC_DIR = Path(__file__).resolve().parent / "static"


async def _run_in_process_scheduler_loop(settings: Settings) -> None:
    """In-process scheduler loop gated by a Redis leader lock."""
    import structlog

    log = structlog.get_logger("app.main")
    await asyncio.sleep(15)  # initial warmup delay
    while True:
        try:
            redis_conn = get_redis()
            acquired = True
            if redis_conn is not None:
                lock_ttl = max(60, settings.IN_PROCESS_SYNC_INTERVAL_SECONDS - 5)
                acquired = bool(
                    await redis_conn.set("scheduler:leader_lock", "1", ex=lock_ttl, nx=True)
                )
            if acquired:
                await run_direct_sync_cycle()
            else:
                log.debug("in_process_scheduler_skipped_not_leader")
        except asyncio.CancelledError:
            break
        except Exception as loop_exc:
            log.error("in_process_scheduler_loop_error", error=str(loop_exc))
        await asyncio.sleep(settings.IN_PROCESS_SYNC_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    """Application startup and shutdown lifespan management."""
    settings = get_settings()
    log_lvl = "DEBUG" if settings.DEBUG else "INFO"
    setup_logging(is_production=settings.is_production, log_level=log_lvl)
    logger = get_logger("app.main")

    # Fail-fast validation of required environment variables
    validate_startup_config(settings)

    logger.info("app_starting", env=settings.ENVIRONMENT, host=settings.HOST, port=settings.PORT)

    # Optional Sentry initialization (PII disabled + before_send scrubber)
    if settings.SENTRY_DSN:
        sentry_sdk.init(  # type: ignore[call-arg]
            dsn=settings.SENTRY_DSN.get_secret_value(),
            environment=settings.ENVIRONMENT,
            traces_sample_rate=0.1 if settings.is_production else 1.0,
            send_default_pii=False,
            before_send=sentry_before_send,
        )
        logger.info("sentry_initialized")

    # Connect to infrastructure dependencies
    try:
        await init_supabase(settings)
    except Exception as exc:
        logger.error("supabase_init_error", error=str(exc))
        if settings.ENVIRONMENT in ("staging", "production"):
            raise RuntimeError(f"Mandatory Supabase initialization failed: {exc}") from exc

    try:
        await init_redis(settings)
    except Exception as exc:
        logger.error("redis_init_error", error=str(exc))
        if settings.ENVIRONMENT in ("staging", "production"):
            await close_supabase()
            raise RuntimeError(f"Mandatory Redis initialization failed: {exc}") from exc

    try:
        await init_arq_pool(settings)
    except Exception as exc:
        logger.warning("arq_pool_init_error", error=str(exc))

    # Configure Telegram webhook if in webhook mode
    if settings.TELEGRAM_MODE == "webhook":
        try:
            tg_client = TelegramClient(settings=settings)
            webhook_url = f"{settings.PUBLIC_BASE_URL.rstrip('/')}/api/v1/telegram/webhook"
            secret_token = settings.TELEGRAM_WEBHOOK_SECRET.get_secret_value()
            success = await tg_client.set_webhook(url=webhook_url, secret_token=secret_token)
            if success:
                logger.info("telegram_webhook_configured", url=webhook_url)
            else:
                logger.error("telegram_webhook_setup_failed", url=webhook_url)

            info = await tg_client.get_webhook_info()
            if info:
                logger.info(
                    "telegram_webhook_info",
                    url=info.get("url"),
                    pending_update_count=info.get("pending_update_count"),
                    last_error_message=info.get("last_error_message"),
                )
        except Exception as exc:
            logger.error("telegram_webhook_startup_error", error=str(exc))

    # Free-tier In-Process Scheduler (runs inside Web Service only when no worker is active)
    sync_task: asyncio.Task[None] | None = None
    if settings.ENABLE_IN_PROCESS_SCHEDULER and settings.ENVIRONMENT != "test":
        redis_conn = get_redis()
        if redis_conn is not None:
            worker_active = False
            with suppress(Exception):
                worker_active = bool(await redis_conn.get("scheduler:worker_active"))
            if worker_active:
                logger.error(
                    "dual_scheduler_conflict_detected",
                    message="ARQ worker is active while ENABLE_IN_PROCESS_SCHEDULER=true",
                )
                if settings.ENVIRONMENT in ("staging", "production"):
                    raise RuntimeError(
                        "Cannot start in-process scheduler while ARQ worker is active"
                    )
                # In development, refuse to start the duplicate scheduler
                sync_task = None
            else:
                sync_task = asyncio.create_task(_run_in_process_scheduler_loop(settings))
        else:
            sync_task = asyncio.create_task(_run_in_process_scheduler_loop(settings))
        if sync_task is not None:
            logger.info(
                "in_process_scheduler_started",
                interval_seconds=settings.IN_PROCESS_SYNC_INTERVAL_SECONDS,
            )

    yield

    if sync_task:
        sync_task.cancel()
        with suppress(asyncio.CancelledError):
            await sync_task

    logger.info("app_shutting_down")
    await close_redis()
    await close_supabase()
    logger.info("app_shutdown_complete")


def create_app(settings: Settings | None = None) -> FastAPI:
    """FastAPI application factory."""
    cfg = settings or get_settings()
    validate_startup_config(cfg)

    app = FastAPI(
        title="Email Agent API",
        description="Production-grade AI email agent backend with Groq, Gmail, and Telegram.",
        version="1.0.0",
        docs_url="/docs" if not cfg.is_production else None,
        redoc_url="/redoc" if not cfg.is_production else None,
        openapi_url="/openapi.json" if not cfg.is_production else None,
        lifespan=lifespan,
        swagger_ui_parameters={"withCredentials": True, "persistAuthorization": True},
    )

    setup_middleware(app, cfg)
    register_exception_handlers(app)

    # Top-level health endpoints for ingress / load-balancers
    @app.get("/healthz", tags=["Health"], status_code=status.HTTP_200_OK)
    async def root_healthz() -> dict[str, object]:
        return {
            "status": "ok",
            "telegram": {
                "mode": cfg.TELEGRAM_MODE,
                "bot_username": f"@{cfg.TELEGRAM_BOT_USERNAME.lstrip('@')}",
                "status": "configured" if cfg.TELEGRAM_BOT_TOKEN else "disabled",
            },
        }

    @app.get("/readyz", tags=["Health"])
    async def root_readyz(response: Response) -> dict[str, object]:
        db_ok, db_detail = await check_supabase_health()
        redis_ok, redis_detail = await check_redis_health()

        redis_mem_warning = False
        redis_mem_pct: float | None = None
        scheduler_status = "unknown"

        try:
            redis = get_redis()
            if redis and redis_ok:
                now_mono = time.monotonic()
                cached = getattr(root_readyz, "_mem_cache", None)
                if cached is not None and now_mono - cached[0] < 10.0:
                    redis_mem_pct, redis_mem_warning = cached[1], cached[2]
                else:
                    mem_info = await redis.info("memory")
                    if isinstance(mem_info, dict):
                        used = int(mem_info.get("used_memory", 0))
                        max_mem = int(mem_info.get("maxmemory", 0))
                        if max_mem > 0:
                            redis_mem_pct = round((used / max_mem) * 100.0, 2)
                            if redis_mem_pct >= 80.0:
                                redis_mem_warning = True
                                get_logger("app.main").warning(
                                    "redis_memory_high_usage", used_pct=redis_mem_pct
                                )
                    root_readyz._mem_cache = (now_mono, redis_mem_pct, redis_mem_warning)  # type: ignore[attr-defined]
                hb = await redis.get("scheduler:heartbeat")
                scheduler_status = "healthy" if hb else "stale"
        except Exception:
            pass

        is_ready = db_ok and redis_ok
        if not is_ready:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {
            "status": "ready" if is_ready else "degraded",
            "services": {
                "database": {
                    "healthy": db_ok,
                    "detail": "ok"
                    if db_ok
                    else ("unavailable" if cfg.is_production else db_detail),
                },
                "redis": {
                    "healthy": redis_ok,
                    "detail": (
                        "ok" if redis_ok else ("unavailable" if cfg.is_production else redis_detail)
                    ),
                    "memory_warning": redis_mem_warning,
                    "memory_used_pct": redis_mem_pct,
                },
                "scheduler": {
                    "status": scheduler_status,
                },
            },
        }

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics(
        authorization: str | None = Header(default=None),
    ) -> PlainTextResponse:
        if not cfg.METRICS_ENABLED:
            return PlainTextResponse("Not Found", status_code=status.HTTP_404_NOT_FOUND)
        expected = cfg.METRICS_TOKEN.get_secret_value() if cfg.METRICS_TOKEN else ""
        provided = ""
        if authorization and authorization.lower().startswith("bearer "):
            provided = authorization.split(" ", 1)[1].strip()
        if not expected or not provided or not hmac.compare_digest(provided, expected):
            return PlainTextResponse("Unauthorized", status_code=status.HTTP_401_UNAUTHORIZED)
        return PlainTextResponse(
            content=get_metrics_registry().render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    # Public landing, legal, and icon routes (for Google OAuth Branding & favicons)
    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def home_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_home_page(cfg.TELEGRAM_BOT_USERNAME),
            headers={"Cache-Control": "public, max-age=300"},
        )

    @app.get("/privacy", response_class=HTMLResponse, include_in_schema=False)
    async def privacy_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_privacy_page(cfg.TELEGRAM_BOT_USERNAME),
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/terms", response_class=HTMLResponse, include_in_schema=False)
    async def terms_page() -> HTMLResponse:
        return HTMLResponse(
            content=render_terms_page(cfg.TELEGRAM_BOT_USERNAME),
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @app.get("/logo.svg", include_in_schema=False)
    async def logo_svg() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "logo.svg",
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/favicon.svg", include_in_schema=False)
    async def favicon_svg() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "favicon.svg",
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon_ico() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "favicon.ico",
            media_type="image/x-icon",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/app-icon.png", include_in_schema=False)
    async def app_icon_png() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "app-icon.png",
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    # API v1 routes
    app.include_router(api_router)

    return app


app = create_app()
