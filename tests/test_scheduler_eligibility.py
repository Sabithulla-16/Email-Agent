"""Regression tests for decoupled scheduler & strict BYOK Groq key eligibility."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.queue.worker import run_user_sync_pipeline, scheduler_cron_job


def _make_user(prefs: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        timezone="Asia/Kolkata",
        digest_time="09:00",
        next_digest_at=datetime.now(UTC),
        prefs=prefs if prefs is not None else {},
    )


def _make_ctx(user: SimpleNamespace, *, groq_key: str | None = "gsk_user_key") -> dict:
    sync_svc = MagicMock()
    sync_svc.sync_user_emails = AsyncMock(return_value={"synced": 3})

    email_item = SimpleNamespace(id=uuid4(), labels=[])
    email_repo = MagicMock()
    email_repo.list_by_user = AsyncMock(return_value=[email_item])
    email_repo.get_analysis = AsyncMock(return_value=None)
    email_repo.get_by_id = AsyncMock(return_value=email_item)
    email_repo.upsert_analysis = AsyncMock(
        return_value=SimpleNamespace(needs_reply=False, risk_flags=[])
    )

    groq_svc = MagicMock()
    groq_svc.analyze_email = AsyncMock(return_value=MagicMock())

    user_repo = MagicMock()
    user_repo.get_by_id = AsyncMock(return_value=user)

    auth_svc = MagicMock()
    auth_svc.get_user_groq_api_key = AsyncMock(return_value=groq_key)

    approval_svc = MagicMock()
    approval_svc.auth_service = auth_svc
    approval_svc.generate_draft_for_email = AsyncMock()

    return {
        "sync_service": sync_svc,
        "email_repo": email_repo,
        "groq_service": groq_svc,
        "approval_service": approval_svc,
        "notification_service": MagicMock(),
        "draft_repo": MagicMock(),
        "user_repo": user_repo,
        "auth_service": auth_svc,
    }


@pytest.mark.asyncio
async def test_sync_runs_without_personal_groq_key_and_never_uses_server_key() -> None:
    user = _make_user(prefs={})
    ctx = _make_ctx(user, groq_key=None)
    res = await run_user_sync_pipeline(ctx, str(user.id))

    ctx["sync_service"].sync_user_emails.assert_awaited_once_with(str(user.id))
    assert res["new_emails_synced"] == 3
    assert res["emails_analyzed"] == 0
    assert res["status"] == "awaiting_groq_key"
    ctx["groq_service"].analyze_email.assert_not_awaited()


@pytest.mark.asyncio
async def test_decryption_failure_never_falls_back_to_server_key() -> None:
    user = _make_user(prefs={"groq_api_key_encrypted": "enc:v1:corrupted"})
    ctx = _make_ctx(user, groq_key=None)
    res = await run_user_sync_pipeline(ctx, str(user.id))

    assert res["new_emails_synced"] == 3
    assert res["emails_analyzed"] == 0
    assert res["status"] == "awaiting_groq_key"
    ctx["groq_service"].analyze_email.assert_not_awaited()


@pytest.mark.asyncio
async def test_personal_groq_key_runs_analysis_without_telegram() -> None:
    user = _make_user(prefs={"groq_api_key_encrypted": "enc:v1:valid"})
    ctx = _make_ctx(user, groq_key="gsk_personal_123")
    res = await run_user_sync_pipeline(ctx, str(user.id))

    assert res["new_emails_synced"] == 3
    assert res["emails_analyzed"] == 1
    ctx["groq_service"].analyze_email.assert_awaited_once_with(
        ctx["email_repo"].get_by_id.return_value, api_key="gsk_personal_123"
    )


@pytest.mark.asyncio
async def test_ai_disabled_syncs_gmail_without_running_llm() -> None:
    user = _make_user(
        prefs={"groq_api_key_encrypted": "enc:v1:valid", "ai_processing_enabled": False}
    )
    ctx = _make_ctx(user, groq_key="gsk_personal_123")
    res = await run_user_sync_pipeline(ctx, str(user.id))

    assert res["new_emails_synced"] == 3
    assert res["emails_analyzed"] == 0
    assert res["status"] == "ai_disabled"
    ctx["groq_service"].analyze_email.assert_not_awaited()


@pytest.mark.asyncio
async def test_scheduler_cron_enqueues_sync_without_telegram_or_groq_key() -> None:
    user_no_keys = _make_user(prefs={})
    user_disabled = _make_user(prefs={"gmail_sync_enabled": False})

    user_repo = MagicMock()
    user_repo.claim_due_users = AsyncMock(return_value=[])
    user_repo.list_active_users = AsyncMock(return_value=[user_no_keys, user_disabled])

    telegram_repo = MagicMock()
    telegram_repo.get_link_by_user_id = AsyncMock(return_value=None)

    redis = MagicMock()
    redis.setex = AsyncMock()
    redis.enqueue_job = AsyncMock()

    ctx = {
        "user_repo": user_repo,
        "telegram_repo": telegram_repo,
        "redis": redis,
        "settings": None,
    }
    res = await scheduler_cron_job(ctx)
    assert res["synced_users"] == 1
    redis.enqueue_job.assert_any_await(
        "run_user_sync_pipeline",
        str(user_no_keys.id),
        _job_id=redis.enqueue_job.call_args.kwargs["_job_id"],
    )
