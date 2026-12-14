"""WP-2 tests: proxy trust removal, 3-tier fail-closed rate limiting, security headers, Telegram."""

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from app.core.config import Settings, get_settings
from app.core.errors import RateLimitExceededError
from app.core.rate_limit import (
    _INCR_WITH_EXPIRE_LUA,
    check_daily_cap,
    check_rate_limit,
    get_client_ip,
)
from app.main import create_app
from app.models.db import UserRow
from app.services.telegram_client import TelegramClient

ROOT = Path(__file__).resolve().parent.parent


def test_no_blanket_proxy_trust_in_deployment_files() -> None:
    """Ensure render blueprints, Dockerfile.api, and docker-compose do not trust all proxies."""
    for rel in ("render.yaml", "render.staging.yaml", "Dockerfile.api"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "--forwarded-allow-ips" not in text, f"{rel} must not set --forwarded-allow-ips"
        assert "--proxy-headers" not in text, f"{rel} must not enable uvicorn --proxy-headers"

    compose_text = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "127.0.0.1:8000:8000" in compose_text


def test_rate_limit_lua_script_sets_atomic_expiry() -> None:
    """Verify Lua script sets EXPIRE atomically on first increment or missing TTL."""
    assert 'redis.call("INCR", KEYS[1])' in _INCR_WITH_EXPIRE_LUA
    assert 'redis.call("EXPIRE", KEYS[1]' in _INCR_WITH_EXPIRE_LUA
    assert 'redis.call("TTL", KEYS[1]) == -1' in _INCR_WITH_EXPIRE_LUA


@pytest.mark.asyncio
async def test_rate_limit_fail_closed_tier2_when_redis_raises() -> None:
    """With Redis raising, Tier-2 in-process limiter enforces limit and logs WARN."""
    broken_redis = MagicMock()
    broken_redis.eval = AsyncMock(side_effect=ConnectionError("redis down"))

    with (
        patch("app.core.rate_limit.get_redis", return_value=broken_redis),
        patch("app.core.rate_limit.logger") as mock_logger,
    ):
        await check_rate_limit("rl:wp2:tier2", limit=2, window_seconds=60)
        await check_rate_limit("rl:wp2:tier2", limit=2, window_seconds=60)
        with pytest.raises(RateLimitExceededError) as exc_info:
            await check_rate_limit("rl:wp2:tier2", limit=2, window_seconds=60)
        assert exc_info.value.status_code == 429
        assert mock_logger.warning.call_count == 3


@pytest.mark.asyncio
async def test_rate_limit_tier3_denies_when_fallback_fails() -> None:
    """If both Redis and Tier-2 fallback fail, deny with 429 and log ERROR."""
    with (
        patch("app.core.rate_limit.get_redis", return_value=None),
        patch("app.core.rate_limit._in_process_limiter") as mock_fallback,
        patch("app.core.rate_limit.logger") as mock_logger,
    ):
        mock_fallback.incr.side_effect = RuntimeError("memory failure")
        with pytest.raises(RateLimitExceededError) as exc_info:
            await check_rate_limit("rl:wp2:tier3", limit=5, window_seconds=60)
        assert exc_info.value.status_code == 429
        mock_logger.error.assert_called_once()


@pytest.mark.asyncio
async def test_daily_cap_fails_closed_when_redis_down() -> None:
    """check_daily_cap must also enforce limit via Tier-2 when Redis is unavailable."""
    uid = uuid4()
    with patch("app.core.rate_limit.get_redis", return_value=None):
        await check_daily_cap("llm_calls", uid, daily_limit=1)
        with pytest.raises(RateLimitExceededError) as exc_info:
            await check_daily_cap("llm_calls", uid, daily_limit=1)
        assert exc_info.value.status_code == 429


@pytest.mark.asyncio
async def test_spoofed_xff_does_not_reset_user_rate_limit_budget() -> None:
    """Rotating X-Forwarded-For must not bypass per-user rate limit on sync."""
    from app.api.deps import get_current_user, verify_csrf
    from app.api.v1.emails import get_sync_service

    uid = uuid4()
    now = datetime.now(UTC)
    caller = UserRow(
        id=uid,
        google_sub="sub-xff",
        email="xff@example.com",
        name="XFF",
        created_at=now,
        updated_at=now,
    )
    mock_sync = MagicMock()
    mock_sync.sync_user_emails = AsyncMock(return_value={"synced": 0})
    settings = Settings(
        ENVIRONMENT="test",
        RATE_LIMIT_SYNC_PER_HOUR=1,
        TRUSTED_PROXY_IPS=["10.0.0.0/8"],
    )
    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_current_user] = lambda: caller
    app.dependency_overrides[get_sync_service] = lambda: mock_sync
    app.dependency_overrides[verify_csrf] = lambda: None

    try:
        with (
            patch("app.core.rate_limit.get_redis", return_value=None),
            patch("app.api.v1.emails.get_settings", return_value=settings),
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                r1 = await ac.post(
                    "/api/v1/sync",
                    headers={
                        "X-Forwarded-For": "198.51.100.1",
                        "X-Requested-With": "XMLHttpRequest",
                    },
                )
                r2 = await ac.post(
                    "/api/v1/sync",
                    headers={
                        "X-Forwarded-For": "198.51.100.2",
                        "X-Requested-With": "XMLHttpRequest",
                    },
                )
        assert r1.status_code == 200
        assert r2.status_code == 429
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_security_headers_and_hsts_environment_behavior() -> None:
    """Verify Permissions-Policy, CSP, and HSTS (present in prod, absent on local HTTP)."""
    dev_settings = Settings(ENVIRONMENT="development")
    dev_app = create_app(dev_settings)
    dev_app.dependency_overrides[get_settings] = lambda: dev_settings

    with patch("app.core.middleware.get_settings", return_value=dev_settings):
        async with AsyncClient(
            transport=ASGITransport(app=dev_app), base_url="http://localhost"
        ) as ac:
            res_dev = await ac.get("/healthz")
            res_html = await ac.get("/privacy")

    assert res_dev.headers["X-Content-Type-Options"] == "nosniff"
    assert res_dev.headers["X-Frame-Options"] == "DENY"
    assert res_dev.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert res_dev.headers["Permissions-Policy"] == "geolocation=(), microphone=(), camera=()"
    assert "Strict-Transport-Security" not in res_dev.headers

    csp = res_html.headers["Content-Security-Policy"]
    assert "'unsafe-inline'" in csp
    assert "https://fonts.googleapis.com" in csp
    assert "https://fonts.gstatic.com" in csp

    prod_settings = Settings(
        ENVIRONMENT="production",
        PUBLIC_BASE_URL="https://email-agent.onrender.com",
        GOOGLE_CLIENT_ID="real-client-id.apps.googleusercontent.com",
        GOOGLE_CLIENT_SECRET="real-client-secret-val",
        GOOGLE_REDIRECT_URI="https://email-agent.onrender.com/api/v1/auth/google/callback",
        TELEGRAM_BOT_TOKEN="987654321:AAECorrectProductionToken",
        APP_SECRET_KEY="prod-app-secret-key-at-least-32-chars!!",
        TOKEN_ENCRYPTION_KEY="prod-aes-key-32-characters-exact",
        SUPABASE_URL="https://project.supabase.co",
        SUPABASE_SECRET_KEY="prod-supabase-secret-key-at-least-32-ch",
        GROQ_API_KEY="prod-groq-api-key-at-least-32-chars!!",
        TELEGRAM_WEBHOOK_SECRET="prod-telegram-webhook-secret-32-ch!",
        CRON_SECRET="prod-cron-secret-key-at-least-32-chars!",
    )
    prod_app = create_app(prod_settings)
    with patch("app.core.middleware.get_settings", return_value=prod_settings):
        async with AsyncClient(transport=ASGITransport(app=prod_app), base_url="http://test") as ac:
            res_prod = await ac.get("/healthz")
    assert "max-age=31536000" in res_prod.headers["Strict-Transport-Security"]


@pytest.mark.asyncio
async def test_telegram_webhook_401_and_200_and_allowed_updates() -> None:
    """Missing/wrong secret returns 401; valid secret returns 200; set_webhook scopes updates."""
    from app.api.v1.telegram import get_telegram_service
    from app.services.telegram_service import TelegramService

    settings = Settings(
        ENVIRONMENT="test",
        TELEGRAM_WEBHOOK_SECRET="super-secret-webhook-token-32-chars",
        TELEGRAM_IP_ALLOWLIST_ENABLED=False,
    )
    real_svc = TelegramService(
        telegram_repo=MagicMock(),
        user_repo=MagicMock(),
        email_repo=MagicMock(),
        draft_repo=MagicMock(),
        approval_service=MagicMock(),
        notification_service=MagicMock(),
        settings=settings,
    )
    real_svc.process_webhook_update = AsyncMock()  # type: ignore[method-assign]

    app = create_app(settings)
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_telegram_service] = lambda: real_svc

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            r_missing = await ac.post("/api/v1/telegram/webhook", json={"update_id": 1})
            r_wrong = await ac.post(
                "/api/v1/telegram/webhook",
                json={"update_id": 1},
                headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
            )
            r_ok = await ac.post(
                "/api/v1/telegram/webhook",
                json={"update_id": 1},
                headers={"X-Telegram-Bot-Api-Secret-Token": "super-secret-webhook-token-32-chars"},
            )
        assert r_missing.status_code == 401
        assert r_wrong.status_code == 401
        assert r_ok.status_code == 200
    finally:
        app.dependency_overrides.clear()

    # Verify set_webhook passes secret_token and scopes allowed_updates
    tg_client = TelegramClient(bot_token="123:abc")
    with patch.object(tg_client, "_post_request", new_callable=AsyncMock) as mock_post:
        mock_post.return_value = {"ok": True}
        ok = await tg_client.set_webhook(url="https://example.com/hook", secret_token="sec")
    assert ok is True
    method, payload = mock_post.call_args[0]
    assert method == "setWebhook"
    assert payload["secret_token"] == "sec"
    assert payload["allowed_updates"] == ["message", "callback_query"]


def test_spoofed_xff_rejected_by_get_client_ip() -> None:
    """Untrusted peer cannot spoof client IP via X-Forwarded-For."""
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/telegram/webhook",
        "headers": [(b"x-forwarded-for", b"149.154.160.10")],
        "client": ("198.51.100.42", 12345),
    }
    req = Request(scope)
    assert get_client_ip(req, ["10.0.0.0/8"]) == "198.51.100.42"
