"""Supabase async client lifecycle and connection management."""

import asyncio
from contextlib import suppress

import structlog
from postgrest.types import CountMethod

from app.core.config import Settings, get_settings
from supabase import AsyncClient, create_async_client

logger = structlog.get_logger("app.db.client")

_supabase_client: AsyncClient | None = None
_HEALTH_TIMEOUT_SECONDS = 5.0


async def init_supabase(
    settings: Settings | None = None,
    *,
    max_attempts: int = 3,
    base_delay: float = 0.5,
) -> AsyncClient:
    """Initialize the singleton async Supabase client with bounded retries and verification."""
    global _supabase_client
    if _supabase_client is not None:
        return _supabase_client

    cfg = settings or get_settings()
    url = cfg.SUPABASE_URL
    # Server-side ONLY secret key (never anon key)
    key = cfg.SUPABASE_SECRET_KEY.get_secret_value()

    last_exc: Exception | None = None
    for attempt in range(max_attempts):
        client: AsyncClient | None = None
        try:
            logger.info("initializing_supabase_client", url=url, attempt=attempt + 1)
            client = await create_async_client(url, key)
            # Verify connectivity only in staging/production or when explicitly reachable
            if cfg.ENVIRONMENT in ("staging", "production"):
                await asyncio.wait_for(
                    client.table("users").select("id", count=CountMethod.exact).limit(0).execute(),
                    timeout=_HEALTH_TIMEOUT_SECONDS,
                )
            _supabase_client = client
            return _supabase_client
        except Exception as exc:
            last_exc = exc
            if client is not None:
                await _close_client_transport(client)
            logger.warning(
                "supabase_init_attempt_failed",
                attempt=attempt + 1,
                max_attempts=max_attempts,
                error=str(exc),
            )
            if attempt < max_attempts - 1:
                await asyncio.sleep(base_delay * (2**attempt))

    assert last_exc is not None
    raise last_exc


async def _close_client_transport(client: AsyncClient) -> None:
    """Best-effort cleanup of underlying PostgREST/httpx transport."""
    postgrest = getattr(client, "postgrest", None)
    session = getattr(postgrest, "session", None)
    if session is not None and hasattr(session, "aclose"):
        with suppress(Exception):
            await session.aclose()


def get_supabase() -> AsyncClient:
    """Get the active async Supabase client instance."""
    if _supabase_client is None:
        raise RuntimeError("Supabase client has not been initialized. Call init_supabase() first.")
    return _supabase_client


async def close_supabase() -> None:
    """Close the Supabase client if open."""
    global _supabase_client
    if _supabase_client is not None:
        await _close_client_transport(_supabase_client)
        _supabase_client = None
    logger.info("supabase_client_closed")


async def check_supabase_health() -> tuple[bool, str]:
    """Check connectivity to Supabase.

    Returns (healthy: bool, detail: str).
    """
    if _supabase_client is None:
        return False, "Supabase client not initialized"
    try:
        await asyncio.wait_for(
            _supabase_client.table("users")
            .select("id", count=CountMethod.exact)
            .limit(0)
            .execute(),
            timeout=_HEALTH_TIMEOUT_SECONDS,
        )
        return True, "connected"
    except Exception as exc:
        logger.warning("supabase_health_check_failed", error=str(exc))
        return False, str(exc)
