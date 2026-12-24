"""Tests for /radar and /followups tracking, filtering, and decryption."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.vault import TokenVault
from app.models.db import DraftStatus
from app.services.followup_service import FollowupService


@pytest.mark.asyncio
async def test_radar_excludes_already_replied_emails_and_includes_followups(monkeypatch) -> None:
    vault = TokenVault(
        Settings(
            ENVIRONMENT="test",
            APP_SECRET_KEY="a" * 40,
            TOKEN_ENCRYPTION_KEY="k" * 32,
        )
    )
    monkeypatch.setattr("app.services.followup_service.get_token_vault", lambda: vault)

    uid = uuid4()
    replied_id = uuid4()
    pending_id = uuid4()

    email_repo = MagicMock()
    email_repo.list_by_user = AsyncMock(
        return_value=[
            SimpleNamespace(id=replied_id, sender="Alice", subject="Done"),
            SimpleNamespace(id=pending_id, sender="Bob", subject="Waiting"),
        ]
    )
    email_repo.get_analysis = AsyncMock(
        return_value=SimpleNamespace(needs_reply=True, priority="high", summary="Needs reply")
    )

    draft_repo = MagicMock()

    async def _get_draft(email_id, _uid):
        if email_id == replied_id:
            return SimpleNamespace(status=DraftStatus.SENT)
        return SimpleNamespace(status=DraftStatus.PENDING_APPROVAL)

    draft_repo.get_by_email_id = AsyncMock(side_effect=_get_draft)

    future_dt = datetime.now(UTC) + timedelta(days=3)
    commitments_q = MagicMock()
    commitments_q.select.return_value = commitments_q
    commitments_q.eq.return_value = commitments_q
    commitments_q.order.return_value = commitments_q
    commitments_q.execute = AsyncMock(
        return_value=MagicMock(
            data=[
                {
                    "id": str(uuid4()),
                    "email_id": str(replied_id),
                    "promise": vault.encrypt_field("Promise: send report"),
                    "promised_to": vault.encrypt_field("Alice"),
                    "due_date": future_dt.date().isoformat(),
                }
            ]
        )
    )

    followups_q = MagicMock()
    followups_q.select.return_value = followups_q
    followups_q.eq.return_value = followups_q
    followups_q.order.return_value = followups_q
    followups_q.limit.return_value = followups_q
    followups_q.execute = AsyncMock(
        return_value=MagicMock(
            data=[
                {
                    "id": str(uuid4()),
                    "email_id": str(replied_id),
                    "recipient": vault.encrypt_field("alice@example.com"),
                    "subject": vault.encrypt_field("Re: Done"),
                    "due_at": future_dt.isoformat(),
                }
            ]
        )
    )

    client = MagicMock()
    client.table.side_effect = lambda name: commitments_q if name == "commitments" else followups_q

    svc = FollowupService(client=client)
    radar = await svc.get_radar_summary(uid, email_repo=email_repo, draft_repo=draft_repo)

    assert len(radar["waiting_on_you"]) == 1
    assert radar["waiting_on_you"][0]["sender"] == "Bob"
    assert len(radar["waiting_on_others"]) == 2
    assert {item["type"] for item in radar["waiting_on_others"]} == {"commitment", "followup"}


def test_detect_commitments_extracts_promises() -> None:
    svc = FollowupService(client=MagicMock())
    promises = svc.detect_commitments("Thanks! I will send the updated invoice by Friday.")
    assert len(promises) == 1
    assert "send the updated invoice" in promises[0]
