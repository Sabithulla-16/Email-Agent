"""Regression tests for Gmail delivery ledger, timeout ambiguity, and reconciliation."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.errors import ConflictError
from app.models.db import DeliveryOperationRow, DeliveryStatus, DraftRow, DraftStatus
from app.services.approval_service import ApprovalService
from app.services.gmail_client import DeliveryAmbiguousError


def _make_draft(status: DraftStatus = DraftStatus.PENDING_APPROVAL) -> DraftRow:
    now = datetime.now(UTC)
    return DraftRow(
        id=uuid4(),
        user_id=uuid4(),
        email_id=uuid4(),
        status=status,
        current_version=1,
        idempotency_key=f"draft_{uuid4().hex[:16]}",
        expires_at=now + timedelta(days=1),
        created_at=now,
        updated_at=now,
    )


def _setup_service(draft: DraftRow, existing_op: DeliveryOperationRow | None = None):
    draft_repo = MagicMock()
    draft_repo.client = MagicMock()
    draft_repo.get_by_id = AsyncMock(return_value=draft)

    async def _transition(
        draft_id,
        from_status,
        to_status,
        failure_reason=None,
        sent_gmail_msg_id=None,
        user_id=None,
    ):
        _ = (draft_id, from_status, user_id)
        return draft.model_copy(
            update={
                "status": DraftStatus(to_status),
                "failure_reason": failure_reason,
                "sent_gmail_msg_id": sent_gmail_msg_id,
            }
        )

    draft_repo.transition_draft = AsyncMock(side_effect=_transition)
    draft_repo.get_versions = AsyncMock(
        return_value=[SimpleNamespace(body="Hello, thanks for reaching out.")]
    )

    email_repo = MagicMock()
    email_repo.get_by_id = AsyncMock(
        return_value=SimpleNamespace(
            id=draft.email_id,
            user_id=draft.user_id,
            sender_email="alice@example.com",
            reply_to=None,
            subject="Re: Question",
            thread_id="thread-1",
            rfc_message_id="<msg1@example.com>",
            labels=["INBOX"],
        )
    )

    user_repo = MagicMock()
    user_repo.get_by_id = AsyncMock(
        return_value=SimpleNamespace(id=draft.user_id, name="Test User", email="me@example.com")
    )

    auth_service = MagicMock()
    auth_service.get_valid_access_token = AsyncMock(return_value="ya29.fake-token")

    op_id_holder = uuid4()
    now = datetime.now(UTC)
    created_op = DeliveryOperationRow(
        id=op_id_holder,
        operation_id="op_test123",
        user_id=draft.user_id,
        draft_id=draft.id,
        idempotency_key=draft.idempotency_key,
        mime_payload_hash="hash",
        recipient="alice@example.com",
        subject="Re: Question",
        status=DeliveryStatus.SENDING,
        attempt_count=1,
        created_at=now,
        updated_at=now,
    )

    delivery_repo = MagicMock()
    delivery_repo.get_latest_by_draft_id = AsyncMock(return_value=existing_op)
    delivery_repo.create_operation = AsyncMock(return_value=created_op)
    delivery_repo.update_operation_status = AsyncMock(return_value=created_op)
    delivery_repo.record_attempt = AsyncMock()

    svc = ApprovalService(
        draft_repo=draft_repo,
        email_repo=email_repo,
        user_repo=user_repo,
        auth_service=auth_service,
        groq_service=MagicMock(),
        delivery_repo=delivery_repo,
    )
    return svc, delivery_repo


@pytest.mark.asyncio
async def test_timeout_with_sent_reconciliation_recovers_without_duplicate_send() -> None:
    draft = _make_draft()
    svc, delivery_repo = _setup_service(draft)

    with (
        patch("app.services.approval_service.record_audit_safe", new_callable=AsyncMock),
        patch("app.services.approval_service.GmailClient") as mock_gmail_cls,
    ):
        mock_gmail = mock_gmail_cls.return_value
        mock_gmail.send_raw_message = AsyncMock(
            side_effect=DeliveryAmbiguousError("socket timed out")
        )
        mock_gmail.find_sent_message = AsyncMock(return_value="gmail-msg-999")

        result = await svc.approve_and_send(draft.id, draft.user_id)

    assert result.status == DraftStatus.SENT
    assert result.sent_gmail_msg_id == "gmail-msg-999"
    delivery_repo.create_operation.assert_awaited_once()
    delivery_repo.update_operation_status.assert_any_await(
        delivery_repo.create_operation.call_args.kwargs["operation_id"],
        draft.user_id,
        status=DeliveryStatus.SENT,
        sent_gmail_msg_id="gmail-msg-999",
    )


@pytest.mark.asyncio
async def test_timeout_without_sent_match_marks_reconciliation_required_and_blocks_retry() -> None:
    draft = _make_draft()
    svc, delivery_repo = _setup_service(draft)

    with (
        patch("app.services.approval_service.record_audit_safe", new_callable=AsyncMock),
        patch("app.services.approval_service.GmailClient") as mock_gmail_cls,
    ):
        mock_gmail = mock_gmail_cls.return_value
        mock_gmail.send_raw_message = AsyncMock(
            side_effect=DeliveryAmbiguousError("socket timed out")
        )
        mock_gmail.find_sent_message = AsyncMock(return_value=None)

        with pytest.raises(DeliveryAmbiguousError):
            await svc.approve_and_send(draft.id, draft.user_id)

    # Subsequent approval attempt is blocked if delivery operation is reconciliation_required
    ambiguous_op = DeliveryOperationRow(
        id=uuid4(),
        operation_id="op_existing",
        user_id=draft.user_id,
        draft_id=draft.id,
        idempotency_key=draft.idempotency_key,
        mime_payload_hash="hash",
        recipient="alice@example.com",
        status=DeliveryStatus.RECONCILIATION_REQUIRED,
        attempt_count=1,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    svc2, _ = _setup_service(draft, existing_op=ambiguous_op)
    with pytest.raises(ConflictError, match="reconciliation required"):
        await svc2.approve_and_send(draft.id, draft.user_id)


@pytest.mark.asyncio
async def test_manual_reconcile_delivery_resolves_to_failed_when_not_in_sent() -> None:
    draft = _make_draft(status=DraftStatus.RECONCILIATION_REQUIRED)
    existing_op = DeliveryOperationRow(
        id=uuid4(),
        operation_id="op_existing",
        user_id=draft.user_id,
        draft_id=draft.id,
        idempotency_key=draft.idempotency_key,
        mime_payload_hash="hash",
        recipient="alice@example.com",
        status=DeliveryStatus.RECONCILIATION_REQUIRED,
        attempt_count=1,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    svc, delivery_repo = _setup_service(draft, existing_op=existing_op)

    with patch("app.services.approval_service.GmailClient") as mock_gmail_cls:
        mock_gmail_cls.return_value.find_sent_message = AsyncMock(return_value=None)
        result = await svc.reconcile_delivery(draft.id, draft.user_id)

    assert result.status == DraftStatus.FAILED
    delivery_repo.update_operation_status.assert_awaited_once()
