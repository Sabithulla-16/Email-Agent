"""WP-5, WP-6, WP-7 tests: retention encryption/cron, startup config/blueprints, Redis alerting."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

import app.queue.redis as redis_mod
from app.api.v1.cron import verify_cron_auth
from app.core.config import Settings, validate_startup_config
from app.core.errors import ForbiddenError
from app.core.metrics import get_metrics_registry
from app.core.vault import TokenVault
from app.main import create_app
from app.queue.worker import WorkerSettings, retention_cron_job
from app.services.retention_service import RetentionService

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.asyncio
async def test_retention_encrypts_pruned_body_and_is_idempotent() -> None:
    """Retention encrypts placeholder, sets pruned=True, and second run touches zero rows."""
    vault = TokenVault(
        Settings(
            TOKEN_ENCRYPTION_KEY="test-aes-key-32-characters-exact",
            TOKEN_KEY_VERSION=1,
        )
    )
    old_ts = (datetime.now(UTC) - timedelta(days=45)).isoformat()
    rows: dict[str, list[dict[str, object]]] = {
        "emails": [
            {
                "id": str(uuid4()),
                "received_at": old_ts,
                "body_clean": vault.encrypt_field("Sensitive body"),
                "pruned": False,
            }
        ],
        "sessions": [{"id": str(uuid4()), "expires_at": old_ts}],
        "telegram_link_tokens": [{"token_hash": "h1", "expires_at": old_ts}],
        "callback_tokens": [{"token": "c1", "expires_at": old_ts}],
    }

    class FakeTable:
        def __init__(self, name: str) -> None:
            self.name = name
            self._op = ""
            self._payload: dict[str, object] = {}
            self._filters: list[tuple[str, str, object]] = []

        def update(self, payload: dict[str, object]) -> "FakeTable":
            self._op = "update"
            self._payload = payload
            return self

        def delete(self) -> "FakeTable":
            self._op = "delete"
            return self

        def lt(self, col: str, val: object) -> "FakeTable":
            self._filters.append(("lt", col, val))
            return self

        def eq(self, col: str, val: object) -> "FakeTable":
            self._filters.append(("eq", col, val))
            return self

        def _matches(self, r: dict[str, object]) -> bool:
            for op, col, val in self._filters:
                if op == "eq" and r.get(col) != val:
                    return False
                if op == "lt" and str(r.get(col, "")) >= str(val):
                    return False
            return True

        async def execute(self) -> SimpleNamespace:
            tbl = rows[self.name]
            matched = [r for r in tbl if self._matches(r)]
            if self._op == "update":
                for r in matched:
                    r.update(self._payload)
                return SimpleNamespace(data=list(matched))
            if self._op == "delete":
                rows[self.name] = [r for r in tbl if r not in matched]
                return SimpleNamespace(data=matched)
            return SimpleNamespace(data=[])

    fake_client = MagicMock()
    fake_client.table.side_effect = FakeTable

    svc = RetentionService(client=fake_client, vault=vault)
    first = await svc.run_daily_cleanup(retention_days=30)
    assert first["email_bodies"] == 1
    assert first["sessions"] == 1
    assert first["link_tokens"] == 1
    assert first["callback_tokens"] == 1

    # Verify body_clean is encrypted ciphertext (not plaintext!) and decrypts to marker
    stored_body = str(rows["emails"][0]["body_clean"])
    assert stored_body.startswith("enc:v1:")
    assert vault.decrypt_field(stored_body) == "[RETENTION_PRUNED]"
    assert rows["emails"][0]["pruned"] is True

    # Second run must touch zero rows
    second = await svc.run_daily_cleanup(retention_days=30)
    assert second["email_bodies"] == 0
    assert second["sessions"] == 0
    assert second["link_tokens"] == 0
    assert second["callback_tokens"] == 0


def test_retention_cron_registered_in_worker() -> None:
    """Daily retention_cron_job is registered in ARQ WorkerSettings."""
    assert retention_cron_job in WorkerSettings.functions
    assert any(c.coroutine is retention_cron_job for c in WorkerSettings.cron_jobs)


def test_cron_secret_does_not_fallback_to_app_secret_in_production() -> None:
    """In production/staging, missing CRON_SECRET must fail even if APP_SECRET_KEY is sent."""
    prod = Settings(
        ENVIRONMENT="production",
        APP_SECRET_KEY="a" * 32,
        CRON_SECRET=None,
    )
    with pytest.raises(ForbiddenError):
        verify_cron_auth(settings=prod, x_cron_secret="a" * 32)

    prod_with_cron = Settings(
        ENVIRONMENT="production",
        APP_SECRET_KEY="a" * 32,
        CRON_SECRET="c" * 32,
    )
    verify_cron_auth(settings=prod_with_cron, x_cron_secret="c" * 32)


def test_startup_validation_rejects_bad_env_and_dev_bypass_and_weak_secrets() -> None:
    """Unknown ENVIRONMENT, dev-mode public URL, and short secrets all abort startup."""
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="Production")  # type: ignore[arg-type]

    with pytest.raises(RuntimeError, match="Invalid ENVIRONMENT"):
        validate_startup_config(Settings.model_construct(ENVIRONMENT="Production"))

    with pytest.raises(RuntimeError, match="non-local PUBLIC_BASE_URL"):
        validate_startup_config(
            Settings(ENVIRONMENT="development", PUBLIC_BASE_URL="https://public.example.com")
        )

    weak_prod = Settings(
        ENVIRONMENT="production",
        APP_SECRET_KEY="a" * 32,
        TOKEN_ENCRYPTION_KEY="k" * 32,
        SUPABASE_URL="https://project.supabase.co",
        SUPABASE_SECRET_KEY="short",
        REDIS_URL="rediss://default:password@host:6379",
        GROQ_API_KEY="short",
        GOOGLE_CLIENT_ID="real-client-id.apps.googleusercontent.com",
        GOOGLE_CLIENT_SECRET="real-client-secret-val",
        GOOGLE_REDIRECT_URI="https://email-agent.onrender.com/api/v1/auth/google/callback",
        PUBLIC_BASE_URL="https://email-agent.onrender.com",
        TELEGRAM_BOT_TOKEN="987654321:AAECorrectProductionToken",
        TELEGRAM_MODE="webhook",
        TELEGRAM_WEBHOOK_SECRET="short",
        CRON_SECRET="short",
        METRICS_ENABLED=True,
        METRICS_TOKEN="short",
    )
    with pytest.raises(RuntimeError) as exc_info:
        create_app(weak_prod)
    msg = str(exc_info.value)
    for field in (
        "SUPABASE_SECRET_KEY",
        "GROQ_API_KEY",
        "TELEGRAM_WEBHOOK_SECRET",
        "CRON_SECRET",
        "METRICS_TOKEN",
    ):
        assert field in msg


def test_blueprints_declare_all_required_env_vars() -> None:
    """Both render.yaml and render.staging.yaml declare required env vars."""
    required = (
        "CORS_ORIGINS",
        "FRONTEND_BASE_URL",
        "CRON_SECRET",
        "METRICS_TOKEN",
        "TRUSTED_PROXY_IPS",
        "ENABLE_IN_PROCESS_SCHEDULER",
    )
    for rel in ("render.yaml", "render.staging.yaml"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        for key in required:
            assert key in text, f"{rel} missing {key}"


@pytest.mark.asyncio
async def test_redis_health_alerting_and_recovery() -> None:
    """3 consecutive Redis failures emit CRITICAL alert; /readyz returns 503; recovery resets."""
    redis_mod._consecutive_failures = 0
    broken_redis = MagicMock()
    broken_redis.ping = AsyncMock(side_effect=ConnectionError("connection refused"))
    old_pool = redis_mod._redis_pool
    redis_mod._redis_pool = broken_redis

    app = create_app(Settings(ENVIRONMENT="test"))
    before_failures = get_metrics_registry()._redis_health_check_failures

    try:
        with (
            patch(
                "app.main.check_supabase_health", new_callable=AsyncMock, return_value=(True, "ok")
            ),
            patch("app.queue.redis.logger") as mock_logger,
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                for _ in range(3):
                    r_ready = await ac.get("/readyz")
                    assert r_ready.status_code == 503
                    r_health = await ac.get("/healthz")
                    assert r_health.status_code == 200

            assert mock_logger.error.call_count == 3
            mock_logger.critical.assert_called_once()
            assert mock_logger.critical.call_args[0][0] == "redis_down_alert"
            assert get_metrics_registry()._redis_health_check_failures == before_failures + 3

            # Recovery resets counter
            broken_redis.ping = AsyncMock(return_value=True)
            broken_redis.info = AsyncMock(return_value={"used_memory": 10, "maxmemory": 100})
            broken_redis.get = AsyncMock(return_value="2026-01-01T00:00:00Z")
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                r_ok = await ac.get("/readyz")
                assert r_ok.status_code == 200
            assert redis_mod._consecutive_failures == 0
    finally:
        redis_mod._redis_pool = old_pool
        redis_mod._consecutive_failures = 0
