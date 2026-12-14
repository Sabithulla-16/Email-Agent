"""Redis-backed API rate limiting, daily cost caps, and trusted-proxy IP parsing."""

import inspect
import ipaddress
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import structlog
from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.core.errors import RateLimitExceededError
from app.queue.redis import get_redis

logger = structlog.get_logger("app.core.rate_limit")

_INCR_WITH_EXPIRE_LUA = """
local current = redis.call("INCR", KEYS[1])
if current == 1 or redis.call("TTL", KEYS[1]) == -1 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[1]))
end
return current
"""


class _InProcessRateLimiter:
    """Thread-safe in-process fixed-window fallback when Redis is unavailable."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._windows: dict[str, tuple[int, float]] = {}

    def incr(self, key: str, window_seconds: int) -> tuple[int, int]:
        now = time.monotonic()
        with self._lock:
            # Periodic opportunistic pruning of expired keys
            if len(self._windows) > 1000:
                expired = [k for k, (_, exp) in self._windows.items() if exp <= now]
                for k in expired:
                    del self._windows[k]

            entry = self._windows.get(key)
            if entry is None or entry[1] <= now:
                expires_at = now + window_seconds
                self._windows[key] = (1, expires_at)
                return 1, window_seconds

            count = entry[0] + 1
            self._windows[key] = (count, entry[1])
            ttl = max(1, int(entry[1] - now))
            return count, ttl

    def reset(self) -> None:
        with self._lock:
            self._windows.clear()


_in_process_limiter = _InProcessRateLimiter()


def reset_in_process_rate_limiter() -> None:
    """Clear the Tier-2 in-process rate limiter (for test isolation)."""
    _in_process_limiter.reset()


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


def _apply_tier2_or_deny(
    key: str,
    limit: int,
    window_seconds: int,
    message: str,
    reason: str,
) -> None:
    """Tier-2 in-process fallback with Tier-3 fail-closed denial."""
    logger.warning("rate_limit_redis_fallback", key=key, reason=reason)
    try:
        count, retry_after = _in_process_limiter.incr(key, window_seconds)
    except Exception as exc:
        logger.error("rate_limit_tier3_deny", key=key, error=str(exc))
        raise RateLimitExceededError(
            "Rate limit service unavailable. Please try again later.",
            details={"retry_after": window_seconds},
        ) from exc
    if count > limit:
        raise RateLimitExceededError(
            message,
            details={"retry_after": retry_after},
        )


async def check_rate_limit(key: str, limit: int, window_seconds: int) -> None:
    """Increment an atomic Redis fixed-window counter with 3-tier fail-closed fallback."""
    if limit <= 0:
        return
    msg = "Rate limit exceeded. Please try again later."
    redis = get_redis()
    if not redis:
        _apply_tier2_or_deny(key, limit, window_seconds, msg, "redis_unavailable")
        return
    try:
        raw_count: Any = redis.eval(_INCR_WITH_EXPIRE_LUA, 1, key, str(window_seconds))
        if inspect.isawaitable(raw_count):
            raw_count = await raw_count
        count = int(raw_count)
        if count > limit:
            ttl = await redis.ttl(key)
            retry_after = max(1, int(ttl)) if isinstance(ttl, int) and ttl > 0 else window_seconds
            raise RateLimitExceededError(msg, details={"retry_after": retry_after})
    except RateLimitExceededError:
        raise
    except Exception as exc:
        _apply_tier2_or_deny(key, limit, window_seconds, msg, str(exc))


async def check_daily_cap(
    prefix: str,
    user_id: UUID | str,
    daily_limit: int,
    message: str = "Daily usage limit exceeded. Please try again tomorrow.",
) -> None:
    """Enforce a per-user daily counter in Redis with atomic TTL and fail-closed fallback."""
    if daily_limit <= 0:
        return

    now = datetime.now(UTC)
    day_str = now.strftime("%Y-%m-%d")
    key = f"{prefix}:{user_id}:{day_str}"
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    seconds_left = max(60, int((tomorrow - now).total_seconds()))
    ttl_seconds = seconds_left + 3600

    redis = get_redis()
    if not redis:
        _apply_tier2_or_deny(key, daily_limit, ttl_seconds, message, "redis_unavailable")
        return

    try:
        raw_count: Any = redis.eval(_INCR_WITH_EXPIRE_LUA, 1, key, str(ttl_seconds))
        if inspect.isawaitable(raw_count):
            raw_count = await raw_count
        count = int(raw_count)
        if count > daily_limit:
            raise RateLimitExceededError(
                message,
                details={"retry_after": seconds_left, "daily_limit": daily_limit},
            )
    except RateLimitExceededError:
        raise
    except Exception as exc:
        _apply_tier2_or_deny(key, daily_limit, ttl_seconds, message, str(exc))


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


def _coarse_ip_limit(user_limit: int) -> int:
    """Coarse secondary IP guard above per-user authoritative limit (for shared NATs)."""
    if user_limit <= 0:
        return 0
    return max(user_limit * 3, user_limit + 10)


async def rate_limit_sync(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Coarse per-IP secondary guard on /emails/sync (authoritative limit is per-user)."""
    client_ip = get_client_ip(request, _get_trusted_proxies(settings))
    await check_rate_limit(
        f"rl:sync:ip:{client_ip}",
        limit=_coarse_ip_limit(settings.RATE_LIMIT_SYNC_PER_HOUR),
        window_seconds=3600,
    )


async def rate_limit_qa(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Coarse per-IP secondary guard on /features/qa (authoritative limit is per-user)."""
    client_ip = get_client_ip(request, _get_trusted_proxies(settings))
    await check_rate_limit(
        f"rl:qa:ip:{client_ip}",
        limit=_coarse_ip_limit(settings.RATE_LIMIT_QA_PER_HOUR),
        window_seconds=3600,
    )


async def rate_limit_draft(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Coarse per-IP secondary guard on draft revise/edit (authoritative limit is per-user)."""
    client_ip = get_client_ip(request, _get_trusted_proxies(settings))
    await check_rate_limit(
        f"rl:draft:ip:{client_ip}",
        limit=_coarse_ip_limit(settings.RATE_LIMIT_DRAFT_PER_HOUR),
        window_seconds=3600,
    )


async def rate_limit_export(user_id: UUID | str) -> None:
    """Per-user rate limit on account data export (1 per hour)."""
    await check_rate_limit(
        f"rl:export:user:{user_id}",
        limit=1,
        window_seconds=3600,
    )
