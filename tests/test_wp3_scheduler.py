"""WP-3 tests: single scheduler guard, atomic digest slot claim, and >50 user pagination."""

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models.db import TelegramLinkRow, UserRow
from app.queue.worker import scheduler_cron_job, startup
from app.services.scheduler_runner import run_direct_sync_cycle

ROOT = Path(__file__).resolve().parent.parent


def test_blueprints_disable_in_process_scheduler_and_single_worker() -> None:
    """Blueprints disable in-process scheduler when worker runs; Dockerfile uses 1 worker."""
    for rel in ("render.yaml", "render.staging.yaml"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "ENABLE_IN_PROCESS_SCHEDULER" in text
        assert 'value: "false"' in text

    dockerfile_text = (ROOT / "Dockerfile.api").read_text(encoding="utf-8")
    assert '"--workers", "1"' in dockerfile_text


@pytest.mark.asyncio
async def test_worker_startup_refuses_in_process_scheduler_in_production() -> None:
    """Worker startup fails fast if ENABLE_IN_PROCESS_SCHEDULER=True in production."""
    prod_settings = Settings(
        ENVIRONMENT="production",
        ENABLE_IN_PROCESS_SCHEDULER=True,
        PUBLIC_BASE_URL="https://example.onrender.com",
        GOOGLE_CLIENT_ID="real-client-id.apps.googleusercontent.com",
        GOOGLE_CLIENT_SECRET="real-client-secret-val",
        GOOGLE_REDIRECT_URI="https://example.onrender.com/api/v1/auth/google/callback",
        TELEGRAM_BOT_TOKEN="987654321:AAECorrectProductionToken",
        SUPABASE_URL="https://project.supabase.co",
        APP_SECRET_KEY="prod-app-secret-key-at-least-32-chars!!",
        TOKEN_ENCRYPTION_KEY="prod-aes-key-32-characters-exact",
        SUPABASE_SECRET_KEY="prod-supabase-secret-key-at-least-32-ch",
        GROQ_API_KEY="prod-groq-api-key-at-least-32-chars!!",
        TELEGRAM_WEBHOOK_SECRET="prod-telegram-webhook-secret-32-ch!",
        CRON_SECRET="prod-cron-secret-key-at-least-32-chars!",
    )
    with (
        patch("app.queue.worker.get_settings", return_value=prod_settings),
        pytest.raises(RuntimeError, match="ENABLE_IN_PROCESS_SCHEDULER must be false"),
    ):
        await startup({})


@pytest.mark.asyncio
async def test_lifespan_refuses_in_process_scheduler_when_worker_active() -> None:
    """Web lifespan fails fast in production if worker_active is present and in-process enabled."""
    from app.main import create_app, lifespan

    prod_settings = Settings(
        ENVIRONMENT="production",
        ENABLE_IN_PROCESS_SCHEDULER=True,
        TELEGRAM_MODE="polling",
        PUBLIC_BASE_URL="https://example.onrender.com",
        GOOGLE_CLIENT_ID="real-client-id.apps.googleusercontent.com",
        GOOGLE_CLIENT_SECRET="real-client-secret-val",
        GOOGLE_REDIRECT_URI="https://example.onrender.com/api/v1/auth/google/callback",
        TELEGRAM_BOT_TOKEN="987654321:AAECorrectProductionToken",
        SUPABASE_URL="https://project.supabase.co",
        APP_SECRET_KEY="prod-app-secret-key-at-least-32-chars!!",
        TOKEN_ENCRYPTION_KEY="prod-aes-key-32-characters-exact",
        SUPABASE_SECRET_KEY="prod-supabase-secret-key-at-least-32-ch",
        GROQ_API_KEY="prod-groq-api-key-at-least-32-chars!!",
        TELEGRAM_WEBHOOK_SECRET="prod-telegram-webhook-secret-32-ch!",
        CRON_SECRET="prod-cron-secret-key-at-least-32-chars!",
    )
    fake_redis = MagicMock()
    fake_redis.get = AsyncMock(return_value=b"1")
    app = create_app(prod_settings)

    with (
        patch("app.main.get_settings", return_value=prod_settings),
        patch("app.main.init_supabase", new_callable=AsyncMock),
        patch("app.main.init_redis", new_callable=AsyncMock, return_value=fake_redis),
        patch("app.main.get_redis", return_value=fake_redis),
        patch("app.main.close_supabase", new_callable=AsyncMock),
        patch("app.main.close_redis", new_callable=AsyncMock),
        pytest.raises(RuntimeError, match="Cannot start in-process scheduler"),
    ):
        async with lifespan(app):
            pass


@pytest.mark.asyncio
async def test_concurrent_dispatchers_send_exactly_one_digest() -> None:
    """Two concurrent dispatchers against the same due user send exactly one digest."""
    uid = uuid4()
    now = datetime.now(UTC)
    due_user = UserRow(
        id=uid,
        google_sub="sub-due",
        email="due@example.com",
        name="Due",
        timezone="Asia/Kolkata",
        prefs={"groq_api_key_encrypted": "enc:v1:abc"},
        next_digest_at=now - timedelta(minutes=5),
        created_at=now,
        updated_at=now,
    )

    slot_state = {"next_digest_at": due_user.next_digest_at}
    claim_lock = asyncio.Lock()

    async def atomic_claim(
        _user_id: object, due_before: datetime, next_digest_at: datetime
    ) -> bool:
        async with claim_lock:
            current = slot_state["next_digest_at"]
            if current is not None and current <= due_before:
                slot_state["next_digest_at"] = next_digest_at
                return True
            return False

    mock_user_repo = MagicMock()
    mock_user_repo.list_active_users = AsyncMock(return_value=[due_user])
    mock_user_repo.claim_user_digest_slot = AsyncMock(side_effect=atomic_claim)

    mock_tg_repo = MagicMock()
    mock_tg_repo.get_link_by_user_id = AsyncMock(
        return_value=TelegramLinkRow(
            user_id=uid,
            chat_id=999,
            is_active=True,
            linked_at=now,
            updated_at=now,
        )
    )

    mock_digest = AsyncMock(return_value={"sent": True})
    mock_sync = AsyncMock(return_value={"new_emails_synced": 0, "drafts_created": 0})
    mock_sched = MagicMock()
    mock_sched.dispatch_due_scheduled_emails = AsyncMock(return_value={"sent": 0})

    with (
        patch("app.services.scheduler_runner.get_supabase", return_value=MagicMock()),
        patch("app.services.scheduler_runner.UserRepo", return_value=mock_user_repo),
        patch("app.services.scheduler_runner.TelegramRepo", return_value=mock_tg_repo),
        patch("app.services.scheduler_runner.run_user_sync_pipeline", mock_sync),
        patch("app.services.scheduler_runner.run_user_digest", mock_digest),
        patch("app.services.scheduler_runner.ScheduledEmailService", return_value=mock_sched),
        patch("app.services.scheduler_runner.get_redis", return_value=None),
    ):
        await asyncio.gather(run_direct_sync_cycle(), run_direct_sync_cycle())

    assert mock_digest.await_count == 1


@pytest.mark.asyncio
async def test_scheduler_paginates_beyond_50_active_users() -> None:
    """All 65 active users are processed across paginated batches (50 + 15)."""
    now = datetime.now(UTC)
    users = [
        UserRow(
            id=uuid4(),
            google_sub=f"sub-{i}",
            email=f"u{i}@example.com",
            name=f"U{i}",
            timezone="Asia/Kolkata",
            prefs={"groq_api_key_encrypted": "enc:v1:abc"},
            next_digest_at=now + timedelta(hours=2),
            created_at=now,
            updated_at=now,
        )
        for i in range(65)
    ]

    async def fake_list(limit: int = 50, offset: int = 0) -> list[UserRow]:
        return users[offset : offset + limit]

    mock_user_repo = MagicMock()
    mock_user_repo.list_active_users = AsyncMock(side_effect=fake_list)

    mock_tg_repo = MagicMock()
    mock_tg_repo.get_link_by_user_id = AsyncMock(
        side_effect=lambda uid: TelegramLinkRow(
            user_id=uid,
            chat_id=100,
            is_active=True,
            linked_at=now,
            updated_at=now,
        )
    )
    mock_sync = AsyncMock(return_value={"new_emails_synced": 1, "drafts_created": 0})
    mock_sched = MagicMock()
    mock_sched.dispatch_due_scheduled_emails = AsyncMock(return_value={"sent": 0})

    with (
        patch("app.services.scheduler_runner.get_supabase", return_value=MagicMock()),
        patch("app.services.scheduler_runner.UserRepo", return_value=mock_user_repo),
        patch("app.services.scheduler_runner.TelegramRepo", return_value=mock_tg_repo),
        patch("app.services.scheduler_runner.run_user_sync_pipeline", mock_sync),
        patch("app.services.scheduler_runner.ScheduledEmailService", return_value=mock_sched),
        patch("app.services.scheduler_runner.get_redis", return_value=None),
    ):
        summary = await run_direct_sync_cycle()

    assert summary["claimed_users"] == 65
    assert mock_sync.await_count == 65


@pytest.mark.asyncio
async def test_worker_cron_processes_more_than_50_due_users() -> None:
    """Worker scheduler_cron_job processes >50 due users across batches."""
    now = datetime.now(UTC)
    due_users = [
        UserRow(
            id=uuid4(),
            google_sub=f"w-{i}",
            email=f"w{i}@example.com",
            name=f"W{i}",
            timezone="Asia/Kolkata",
            prefs={"groq_api_key_encrypted": "enc:v1:abc"},
            next_digest_at=now - timedelta(minutes=1),
            created_at=now,
            updated_at=now,
        )
        for i in range(60)
    ]

    batches = [due_users[:50], due_users[50:]]

    async def fake_claim_due(**_kwargs: object) -> list[UserRow]:
        return batches.pop(0) if batches else []

    mock_user_repo = MagicMock()
    mock_user_repo.claim_due_users = AsyncMock(side_effect=fake_claim_due)
    mock_user_repo.claim_user_digest_slot = AsyncMock(return_value=True)

    mock_redis = MagicMock()
    mock_redis.setex = AsyncMock()
    mock_redis.enqueue_job = AsyncMock()

    mock_sched = MagicMock()
    mock_sched.dispatch_due_scheduled_emails = AsyncMock(return_value={"sent": 0})

    ctx = {
        "user_repo": mock_user_repo,
        "redis": mock_redis,
        "settings": SimpleNamespace(),
    }
    with patch("app.queue.worker.ScheduledEmailService", return_value=mock_sched):
        res = await scheduler_cron_job(ctx)

    assert res["claimed_users"] == 60
    assert mock_redis.enqueue_job.await_count == 120
