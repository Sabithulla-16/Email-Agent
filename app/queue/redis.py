"""Redis connection pool and health checks."""

import asyncio
from contextlib import suppress
from typing import Any

import redis.asyncio as aioredis
import structlog

from app.core.config import Settings, get_settings
from app.core.metrics import get_metrics_registry

logger = structlog.get_logger("app.queue.redis")

_redis_pool: aioredis.Redis | None = None
_arq_pool: Any | None = None
_consecutive_failures: int = 0
_REDIS_TIMEOUT_SECONDS = 5.0


async def init_redis(
    settings: Settings | None = None,
    *,
    max_attempts: int = 3,
    base_delay: float = 0.5,
) -> aioredis.Redis:
    """Initialize Redis client pool with socket timeouts, retries, and ping verification."""
    global _redis_pool
    if _redis_pool is not None:
        return _redis_pool

    cfg = settings or get_settings()
    last_exc: Exception | None = None

    for attempt in range(max_attempts):
        pool: aioredis.Redis | None = None
        try:
            logger.info(
                "initializing_redis_pool",
                url=cfg.REDIS_URL.split("@")[-1],
                attempt=attempt + 1,
            )
            pool = aioredis.from_url(  # type: ignore[no-untyped-call]
                cfg.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                socket_timeout=_REDIS_TIMEOUT_SECONDS,
                socket_connect_timeout=_REDIS_TIMEOUT_SECONDS,
                health_check_interval=30,
            )
            if cfg.ENVIRONMENT in ("staging", "production"):
                await asyncio.wait_for(pool.ping(), timeout=_REDIS_TIMEOUT_SECONDS)
            _redis_pool = pool
            return _redis_pool
        except Exception as exc:
            last_exc = exc
            if pool is not None:
                with suppress(Exception):
                    await pool.aclose()
            logger.warning(
                "redis_init_attempt_failed",
                attempt=attempt + 1,
                max_attempts=max_attempts,
                error=str(exc),
            )
            if attempt < max_attempts - 1:
                await asyncio.sleep(base_delay * (2**attempt))

    assert last_exc is not None
    raise last_exc


def get_redis() -> aioredis.Redis | None:
    """Retrieve the Redis client instance or None if not initialized."""
    return _redis_pool


async def close_redis() -> None:
    """Close Redis and ARQ client pools."""
    global _redis_pool, _arq_pool
    if _arq_pool is not None:
        with suppress(Exception):
            await _arq_pool.aclose()
        _arq_pool = None
    if _redis_pool is not None:
        await _redis_pool.aclose()
        _redis_pool = None
        logger.info("redis_pool_closed")


async def init_arq_pool(settings: Settings | None = None) -> Any:
    """Initialize ARQ Redis pool for persistent job enqueueing from the API."""
    global _arq_pool
    if _arq_pool is not None:
        return _arq_pool
    cfg = settings or get_settings()
    if cfg.ENVIRONMENT == "test":
        return None
    from arq import create_pool
    from arq.connections import RedisSettings

    rs = RedisSettings.from_dsn(cfg.REDIS_URL)
    rs.conn_retries = 1
    rs.conn_timeout = 2
    _arq_pool = await create_pool(rs)
    return _arq_pool


def get_arq_pool() -> Any | None:
    """Retrieve the ARQ Redis pool if initialized."""
    return _arq_pool


async def check_redis_health() -> tuple[bool, str]:
    """Check connectivity to Redis server with failure counting and CRITICAL alerting."""
    global _consecutive_failures
    if _redis_pool is None:
        _consecutive_failures += 1
        get_metrics_registry().record_redis_failure()
        logger.error(
            "redis_health_check_failed",
            consecutive_failures=_consecutive_failures,
            error="Redis pool not initialized",
        )
        if _consecutive_failures >= 3:
            logger.critical(
                "redis_down_alert",
                consecutive_failures=_consecutive_failures,
                error="Redis pool not initialized",
            )
        return False, "Redis pool not initialized"
    try:
        pong = await asyncio.wait_for(_redis_pool.ping(), timeout=_REDIS_TIMEOUT_SECONDS)
        if pong:
            _consecutive_failures = 0
            return True, "connected"
        raise RuntimeError("unexpected ping response")
    except Exception as exc:
        _consecutive_failures += 1
        get_metrics_registry().record_redis_failure()
        logger.error(
            "redis_health_check_failed",
            consecutive_failures=_consecutive_failures,
            error=str(exc),
        )
        if _consecutive_failures >= 3:
            logger.critical(
                "redis_down_alert",
                consecutive_failures=_consecutive_failures,
                error=str(exc),
            )
        return False, str(exc)
