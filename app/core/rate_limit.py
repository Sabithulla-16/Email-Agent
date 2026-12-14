"""Redis-backed API rate limiting, daily cost caps, and trusted-proxy IP parsing."""

import ipaddress
from datetime import UTC, datetime, timedelta
from uuid import UUID

import structlog
from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.errors import RateLimitExceededError
from app.queue.redis import get_redis

logger = structlog.get_logger("app.core.rate_limit")


def _parse_networks(
    cidrs: list[str],
) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for raw in cidrs:
        try:
            nets.append(ipaddress.ip_network(raw.strip(), strict=False))
        except ValueError:
            continue
    return nets


def get_client_ip(request: Request, trusted_proxies: list[str]) -> str:
    """Resolve client IP, trusting X-Forwarded-For only from configured trusted proxies."""
    peer_ip = request.client.host if request.client else "127.0.0.1"
    try:
        peer_addr = ipaddress.ip_address(peer_ip)
    except ValueError:
        return peer_ip

    proxy_nets = _parse_networks(trusted_proxies)
    is_trusted_proxy = any(peer_addr in net for net in proxy_nets)
    if is_trusted_proxy:
        xff = request.headers.get("x-forwarded-for", "")
        if xff:
            for part in reversed(xff.split(",")):
                candidate = part.strip()
                try:
                    addr = ipaddress.ip_address(candidate)
                except ValueError:
                    continue
                if any(addr in net for net in proxy_nets):
                    continue
                return candidate
    return peer_ip


async def check_rate_limit(key: str, limit: int, window_seconds: int) -> None:
    """Increment a Redis fixed-window counter with TTL and raise 429 if exceeded."""
    if limit <= 0:
        return
    redis = get_redis()
    if not redis:
        return
    try:
        count = int(await redis.incr(key))
        if count == 1:
            await redis.expire(key, window_seconds)
        if count > limit:
            ttl = await redis.ttl(key)
            retry_after = max(1, int(ttl)) if isinstance(ttl, int) and ttl > 0 else window_seconds
            raise RateLimitExceededError(
                "Rate limit exceeded. Please try again later.",
                details={"retry_after": retry_after},
            )
    except RateLimitExceededError:
        raise
    except Exception as exc:
        logger.warning("rate_limit_redis_error", key=key, error=str(exc))


async def check_daily_cap(
    prefix: str,
    user_id: UUID | str,
    daily_limit: int,
    message: str = "Daily usage limit exceeded. Please try again tomorrow.",
) -> None:
    """Enforce a per-user daily counter in Redis with automatic TTL expiry."""
    if daily_limit <= 0:
        return
    redis = get_redis()
    if not redis:
        return

    now = datetime.now(UTC)
    day_str = now.strftime("%Y-%m-%d")
    key = f"{prefix}:{user_id}:{day_str}"
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    seconds_left = max(60, int((tomorrow - now).total_seconds()))

    try:
        count = int(await redis.incr(key))
        if count == 1:
            await redis.expire(key, seconds_left + 3600)
        if count > daily_limit:
            raise RateLimitExceededError(
                message,
                details={"retry_after": seconds_left, "daily_limit": daily_limit},
            )
    except RateLimitExceededError:
        raise
    except Exception as exc:
        logger.warning("daily_cap_redis_error", key=key, error=str(exc))


def _get_trusted_proxies(settings: Settings) -> list[str]:
    if isinstance(settings.TRUSTED_PROXY_IPS, list):
        return list(settings.TRUSTED_PROXY_IPS)
    return []


async def rate_limit_auth(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Per-IP rate limit for Google OAuth start and callback endpoints."""
    client_ip = get_client_ip(request, _get_trusted_proxies(settings))
    await check_rate_limit(
        f"rl:auth:{client_ip}",
        limit=settings.RATE_LIMIT_AUTH_PER_MIN,
        window_seconds=60,
    )


async def rate_limit_sync(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Per-IP rate limit on /emails/sync."""
    client_ip = get_client_ip(request, _get_trusted_proxies(settings))
    await check_rate_limit(
        f"rl:sync:ip:{client_ip}",
        limit=settings.RATE_LIMIT_SYNC_PER_HOUR,
        window_seconds=3600,
    )


async def rate_limit_qa(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Per-IP rate limit on /features/qa."""
    client_ip = get_client_ip(request, _get_trusted_proxies(settings))
    await check_rate_limit(
        f"rl:qa:ip:{client_ip}",
        limit=settings.RATE_LIMIT_QA_PER_HOUR,
        window_seconds=3600,
    )


async def rate_limit_draft(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Per-IP rate limit on draft revise/edit endpoints."""
    client_ip = get_client_ip(request, _get_trusted_proxies(settings))
    await check_rate_limit(
        f"rl:draft:ip:{client_ip}",
        limit=settings.RATE_LIMIT_DRAFT_PER_HOUR,
        window_seconds=3600,
    )


async def rate_limit_export(user_id: UUID | str) -> None:
    """Per-user rate limit on account data export (1 per hour)."""
    await check_rate_limit(
        f"rl:export:user:{user_id}",
        limit=1,
        window_seconds=3600,
    )
