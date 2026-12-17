"""Health and readiness probe endpoints."""

from typing import Any

from fastapi import APIRouter, Response, status

from app.core.config import get_settings
from app.db.client import check_supabase_health
from app.queue.redis import check_redis_health, get_redis

router = APIRouter(tags=["Health"])


@router.get("/healthz", status_code=status.HTTP_200_OK)
async def healthz() -> dict[str, str]:
    """Lightweight liveness probe independent of external infrastructure."""
    return {"status": "ok"}


@router.get("/readyz")
async def readyz(response: Response) -> dict[str, Any]:
    """Readiness probe checking database (Supabase), queue (Redis), and scheduler heartbeat."""
    cfg = get_settings()
    db_ok, db_detail = await check_supabase_health()
    redis_ok, redis_detail = await check_redis_health()

    scheduler_status = "unknown"
    try:
        redis = get_redis()
        if redis and redis_ok:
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
                "detail": "ok" if db_ok else ("unavailable" if cfg.is_production else db_detail),
            },
            "redis": {
                "healthy": redis_ok,
                "detail": "ok"
                if redis_ok
                else ("unavailable" if cfg.is_production else redis_detail),
            },
            "scheduler": {
                "status": scheduler_status,
            },
        },
    }
