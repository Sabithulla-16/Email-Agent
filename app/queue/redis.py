"""Redis connection pool and health checks."""

import redis.asyncio as aioredis
import structlog

from app.core.config import Settings, get_settings
from app.core.metrics import get_metrics_registry

logger = structlog.get_logger("app.queue.redis")

_redis_pool: aioredis.Redis | None = None
_consecutive_failures: int = 0


async def init_redis(settings: Settings | None = None) -> aioredis.Redis:
    """Initialize Redis client pool."""
    global _redis_pool
    if _redis_pool is not None:
        return _redis_pool

    cfg = settings or get_settings()
    logger.info("initializing_redis_pool", url=cfg.REDIS_URL.split("@")[-1])
    _redis_pool = aioredis.from_url(  # type: ignore[no-untyped-call]
        cfg.REDIS_URL,
        encoding="utf-8",
        decode_responses=True,
    )
    return _redis_pool


def get_redis() -> aioredis.Redis | None:
    """Retrieve the Redis client instance or None if not initialized."""
    return _redis_pool


async def close_redis() -> None:
    """Close Redis client pool."""
    global _redis_pool
    if _redis_pool is not None:
        await _redis_pool.aclose()
        _redis_pool = None
        logger.info("redis_pool_closed")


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
        pong = await _redis_pool.ping()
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
