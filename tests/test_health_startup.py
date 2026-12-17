"""Tests for startup retries, fail-fast behavior, and /healthz vs /readyz."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_settings(env: str = "production") -> Settings:
    is_local = env in ("development", "test")
    base = "http://localhost:8000" if is_local else "https://api.example.com"
    front = "http://localhost:3000" if is_local else "https://app.example.com"
    return Settings(
        ENVIRONMENT=env,
        SUPABASE_URL="https://example.supabase.co",
        SUPABASE_SECRET_KEY="s" * 40,
        APP_SECRET_KEY="a" * 40,
        TOKEN_ENCRYPTION_KEY="k" * 32,
        GROQ_API_KEY="gsk_" + "x" * 32,
        GOOGLE_CLIENT_ID="cid",
        GOOGLE_CLIENT_SECRET="csec",
        GOOGLE_REDIRECT_URI=f"{base}/api/v1/auth/google/callback",
        PUBLIC_BASE_URL=base,
        FRONTEND_BASE_URL=front,
        CORS_ORIGINS=[front],
        TELEGRAM_MODE="webhook",
        TELEGRAM_BOT_TOKEN="123456:ABC-DEF",
        TELEGRAM_WEBHOOK_SECRET="w" * 32,
        CRON_SECRET="c" * 32,
        REDIS_URL="redis://localhost:6379/0",
        ENABLE_IN_PROCESS_SCHEDULER=False,
    )


@pytest.mark.asyncio
async def test_lifespan_fails_fast_in_production_when_supabase_init_fails() -> None:
    cfg = _make_settings("production")
    app = create_app(cfg)
    with (
        patch("app.main.get_settings", return_value=cfg),
        patch("app.main.init_supabase", side_effect=RuntimeError("db unreachable")),
        pytest.raises(RuntimeError, match="Mandatory Supabase initialization failed"),
        TestClient(app),
    ):
        pass


@pytest.mark.asyncio
async def test_lifespan_fails_fast_in_staging_when_redis_init_fails() -> None:
    cfg = _make_settings("staging")
    app = create_app(cfg)
    with (
        patch("app.main.get_settings", return_value=cfg),
        patch("app.main.init_supabase", new_callable=AsyncMock),
        patch("app.main.init_redis", side_effect=RuntimeError("redis unreachable")),
        patch("app.main.close_supabase", new_callable=AsyncMock) as mock_close_sb,
        pytest.raises(RuntimeError, match="Mandatory Redis initialization failed"),
        TestClient(app),
    ):
        pass
    mock_close_sb.assert_awaited_once()


def test_healthz_independent_of_infra_and_readyz_reports_503_when_degraded() -> None:
    cfg = _make_settings("test")
    app = create_app(cfg)
    with (
        patch("app.main.get_settings", return_value=cfg),
        patch("app.main.check_supabase_health", return_value=(False, "conn refused")),
        patch("app.main.check_redis_health", return_value=(True, "connected")),
        patch("app.api.v1.health.check_supabase_health", return_value=(False, "conn refused")),
        patch("app.api.v1.health.check_redis_health", return_value=(True, "connected")),
        patch("app.main.get_redis", return_value=None),
        patch("app.api.v1.health.get_redis", return_value=None),
    ):
        client = TestClient(app, raise_server_exceptions=False)
        r_health = client.get("/healthz")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        r_ready = client.get("/readyz")
        assert r_ready.status_code == 503
        assert r_ready.json()["status"] == "degraded"

        r_v1_ready = client.get("/api/v1/readyz")
        assert r_v1_ready.status_code == 503
        assert r_v1_ready.json()["status"] == "degraded"


@pytest.mark.asyncio
async def test_init_redis_retries_and_succeeds() -> None:
    import app.queue.redis as redis_mod

    redis_mod._redis_pool = None
    cfg = _make_settings("production")
    fake_pool = MagicMock()
    fake_pool.ping = AsyncMock(side_effect=[RuntimeError("temp"), True])
    fake_pool.aclose = AsyncMock()

    with patch("app.queue.redis.aioredis.from_url", return_value=fake_pool):
        pool = await redis_mod.init_redis(cfg, max_attempts=2, base_delay=0.01)
        assert pool is fake_pool
    redis_mod._redis_pool = None
