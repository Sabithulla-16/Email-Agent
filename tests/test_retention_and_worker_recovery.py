"""Tests for retention pruning guards, ARQ retry propagation, and worker shutdown cleanup."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from arq import Retry

from app.core.config import Settings
from app.core.vault import TokenVault
from app.queue.worker import retention_cron_job, shutdown
from app.services.retention_service import RetentionService


def _vault() -> TokenVault:
    return TokenVault(
        Settings(
            ENVIRONMENT="test",
            APP_SECRET_KEY="a" * 40,
            TOKEN_ENCRYPTION_KEY="k" * 32,
        )
    )


@pytest.mark.asyncio
async def test_retention_prunes_body_snippet_embedding_and_protects_active_drafts() -> None:
    protected_id = str(uuid4())
    active_drafts_builder = MagicMock()
    active_drafts_builder.select.return_value = active_drafts_builder
    active_drafts_builder.in_.return_value = active_drafts_builder
    active_drafts_builder.execute = AsyncMock(
        return_value=MagicMock(data=[{"email_id": protected_id}])
    )

    emails_builder = MagicMock()
    emails_builder.update.return_value = emails_builder
    emails_builder.lt.return_value = emails_builder
    emails_builder.eq.return_value = emails_builder
    emails_builder.not_ = emails_builder
    emails_builder.in_.return_value = emails_builder
    emails_builder.execute = AsyncMock(return_value=MagicMock(data=[{"id": "e1"}]))

    client = MagicMock()

    def _table(name: str):
        return active_drafts_builder if name == "drafts" else emails_builder

    client.table.side_effect = _table

    svc = RetentionService(client=client, vault=_vault())
    count = await svc.prune_old_email_bodies(retention_days=30)
    assert count == 1
    update_payload = emails_builder.update.call_args.args[0]
    assert update_payload["pruned"] is True
    assert update_payload["embedding"] is None
    assert update_payload["snippet"].startswith("enc:v1:")
    assert update_payload["body_clean"].startswith("enc:v1:")


@pytest.mark.asyncio
async def test_retention_cron_job_raises_arq_retry_on_failure() -> None:
    with (
        patch("app.queue.worker.get_supabase", return_value=MagicMock()),
        patch(
            "app.queue.worker.RetentionService.run_daily_cleanup",
            new_callable=AsyncMock,
            side_effect=RuntimeError("supabase timeout"),
        ),
        pytest.raises(Retry),
    ):
        await retention_cron_job({"job_try": 1})


@pytest.mark.asyncio
async def test_worker_shutdown_clears_worker_active_key() -> None:
    redis = MagicMock()
    redis.delete = AsyncMock()
    with patch("app.queue.worker.close_supabase", new_callable=AsyncMock) as mock_close:
        await shutdown({"redis": redis})
    redis.delete.assert_awaited_once_with("scheduler:worker_active")
    mock_close.assert_awaited_once()
