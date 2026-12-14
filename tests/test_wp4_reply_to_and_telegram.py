"""WP-4 tests: Reply-To domain safety and Telegram private-chat / link-overwrite guards."""

import base64
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.errors import ConflictError
from app.db.repos.telegram_repo import TelegramRepo
from app.models.db import (
    DraftRow,
    DraftStatus,
    DraftVersionRow,
    EmailRow,
    TelegramLinkRow,
    UserRow,
)
from app.services.approval_service import ApprovalService, resolve_reply_recipient
from app.services.notification_service import NotificationService
from app.services.telegram_service import TelegramService


def _make_email(sender_email: str, reply_to: str | None) -> EmailRow:
    now = datetime.now(UTC)
    return EmailRow(
        id=uuid4(),
        user_id=uuid4(),
        gmail_msg_id="msg-1",
        thread_id="thr-1",
        rfc_message_id="<msg-1@example.com>",
        sender="Alice",
        sender_email=sender_email,
        reply_to=reply_to,
        subject="Hello",
        received_at=now,
        snippet="Hi",
        body_clean="Body",
        has_attachments=False,
        labels=["INBOX"],
        created_at=now,
        updated_at=now,
    )


def test_reply_to_different_domain_falls_back_to_sender() -> None:
    """Off-domain Reply-To must be ignored in favor of sender_email."""
    email = _make_email("alice@company.com", "attacker@evil.example")
    dest, mismatch, ignored = resolve_reply_recipient(email)
    assert dest == "alice@company.com"
    assert mismatch is True
    assert ignored == "attacker@evil.example"


def test_reply_to_same_domain_is_honored() -> None:
    """Same-domain Reply-To is honored with no mismatch."""
    email = _make_email("alice@company.com", "support@COMPANY.COM")
    dest, mismatch, ignored = resolve_reply_recipient(email)
    assert dest == "support@COMPANY.COM"
    assert mismatch is False
    assert ignored is None


@pytest.mark.asyncio
async def test_approve_and_send_uses_sender_on_off_domain_reply_to() -> None:
    """ApprovalService sends MIME To: sender_email when Reply-To is off-domain."""
    uid = uuid4()
    now = datetime.now(UTC)
    email = _make_email("alice@company.com", "attacker@evil.example")
    email.user_id = uid
    draft = DraftRow(
        id=uuid4(),
        user_id=uid,
        email_id=email.id,
        status=DraftStatus.PENDING_APPROVAL,
        current_version=1,
        idempotency_key="idem-1",
        expires_at=now + timedelta(hours=1),
        created_at=now,
        updated_at=now,
    )
    version = DraftVersionRow(
        id=uuid4(),
        draft_id=draft.id,
        version=1,
        body="Thanks!",
        source="llm",
        model="llama",
        created_at=now,
    )
    user = UserRow(
        id=uid,
        google_sub="sub-1",
        email="me@example.com",
        name="Me",
        created_at=now,
        updated_at=now,
    )

    draft_repo = MagicMock()
    draft_repo.client = MagicMock()
    draft_repo.client.table.return_value.insert.return_value.execute = AsyncMock()
    draft_repo.get_by_id = AsyncMock(return_value=draft)

    async def fake_transition(
        draft_id: object,
        from_status: str,
        to_status: str,
        **_kw: object,
    ) -> DraftRow:
        _ = (draft_id, from_status)
        return draft.model_copy(update={"status": DraftStatus(to_status)})

    draft_repo.transition_draft = AsyncMock(side_effect=fake_transition)
    draft_repo.get_versions = AsyncMock(return_value=[version])

    email_repo = MagicMock()
    email_repo.get_by_id = AsyncMock(return_value=email)

    user_repo = MagicMock()
    user_repo.get_by_id = AsyncMock(return_value=user)

    auth_service = MagicMock()
    auth_service.get_valid_access_token = AsyncMock(return_value="tok")

    svc = ApprovalService(
        draft_repo=draft_repo,
        email_repo=email_repo,
        user_repo=user_repo,
        auth_service=auth_service,
        settings=Settings(ENVIRONMENT="test"),
    )

    captured_raw: list[str] = []

    async def fake_send(raw_b64: str, thread_id: str | None = None) -> dict[str, str]:
        _ = thread_id
        captured_raw.append(raw_b64)
        return {"id": "sent-1"}

    with patch("app.services.approval_service.GmailClient") as mock_gmail_cls:
        mock_gmail_cls.return_value.send_raw_message = AsyncMock(side_effect=fake_send)
        await svc.approve_and_send(draft.id, uid)

    raw_mime = base64.urlsafe_b64decode(captured_raw[0] + "==").decode("utf-8")
    assert "To: alice@company.com" in raw_mime
    assert "attacker@evil.example" not in raw_mime


@pytest.mark.asyncio
async def test_notification_shows_real_destination_on_reply_to_mismatch() -> None:
    """Telegram notification button and text display the real destination address."""
    uid = uuid4()
    now = datetime.now(UTC)
    email = _make_email("alice@company.com", "attacker@evil.example")
    email.user_id = uid
    draft = DraftRow(
        id=uuid4(),
        user_id=uid,
        email_id=email.id,
        status=DraftStatus.PENDING_APPROVAL,
        current_version=1,
        idempotency_key="idem-2",
        expires_at=now + timedelta(hours=1),
        created_at=now,
        updated_at=now,
    )
    version = DraftVersionRow(
        id=uuid4(),
        draft_id=draft.id,
        version=1,
        body="Reply text",
        source="llm",
        model="llama",
        created_at=now,
    )
    user = UserRow(
        id=uid,
        google_sub="sub-2",
        email="me@example.com",
        name="Me",
        created_at=now,
        updated_at=now,
    )

    tg_repo = MagicMock()
    tg_repo.create_callback_token = AsyncMock()
    tg_client = MagicMock()
    tg_client.send_message = AsyncMock(return_value={"message_id": 1})

    notif = NotificationService(
        user_repo=MagicMock(),
        email_repo=MagicMock(),
        draft_repo=MagicMock(),
        telegram_repo=tg_repo,
        telegram_client=tg_client,
        settings=Settings(ENVIRONMENT="test"),
    )
    await notif._dispatch_telegram_draft_notification(
        chat_id=12345,
        user=user,
        draft=draft,
        version=version,
        email=email,
        analysis=None,
    )

    kwargs = tg_client.send_message.call_args.kwargs
    assert "alice@company.com" in kwargs["text"]
    assert "Reply-To Mismatch" in kwargs["text"]
    approve_btn = kwargs["reply_markup"]["inline_keyboard"][0][0]["text"]
    assert "alice@company.com" in approve_btn


@pytest.mark.asyncio
async def test_telegram_group_chat_updates_rejected() -> None:
    """Group and supergroup updates (message and callback_query) are rejected."""
    svc = TelegramService(
        telegram_repo=MagicMock(),
        user_repo=MagicMock(),
        email_repo=MagicMock(),
        draft_repo=MagicMock(),
        approval_service=MagicMock(),
        notification_service=MagicMock(),
        settings=Settings(ENVIRONMENT="test"),
    )
    svc.is_update_duplicate = AsyncMock(return_value=False)  # type: ignore[method-assign]
    svc._handle_message = AsyncMock()  # type: ignore[method-assign]
    svc._handle_callback_query = AsyncMock()  # type: ignore[method-assign]

    await svc.process_webhook_update(
        {
            "update_id": 1001,
            "message": {"chat": {"id": -100123, "type": "group"}, "text": "/inbox"},
        }
    )
    await svc.process_webhook_update(
        {
            "update_id": 1002,
            "callback_query": {
                "data": "tok",
                "message": {"chat": {"id": -100456, "type": "supergroup"}, "message_id": 1},
            },
        }
    )
    svc._handle_message.assert_not_awaited()
    svc._handle_callback_query.assert_not_awaited()


@pytest.mark.asyncio
async def test_link_chat_refuses_to_overwrite_other_active_account() -> None:
    """Both TelegramRepo.link_chat and /start deep-link refuse overwriting another account."""
    owner_a = uuid4()
    owner_b = uuid4()
    now = datetime.now(UTC)
    existing_link = TelegramLinkRow(
        user_id=owner_a,
        chat_id=55555,
        is_active=True,
        linked_at=now,
        updated_at=now,
    )

    repo = TelegramRepo(client=MagicMock())
    repo.get_link_by_chat_id = AsyncMock(return_value=existing_link)  # type: ignore[method-assign]

    with pytest.raises(ConflictError):
        await repo.link_chat(user_id=owner_b, chat_id=55555)

    # Also test /start <token> deep-link path
    tg_repo = MagicMock()
    tg_repo.get_link_by_chat_id = AsyncMock(return_value=existing_link)
    tg_repo.consume_link_token = AsyncMock(return_value=owner_b)
    tg_repo.link_chat = AsyncMock()

    tg_client = MagicMock()
    tg_client.send_message = AsyncMock()

    svc = TelegramService(
        telegram_repo=tg_repo,
        user_repo=MagicMock(),
        email_repo=MagicMock(),
        draft_repo=MagicMock(),
        approval_service=MagicMock(),
        notification_service=MagicMock(),
        telegram_client=tg_client,
        settings=Settings(ENVIRONMENT="test"),
    )
    await svc._handle_command(55555, "/start valid_token")
    tg_repo.link_chat.assert_not_awaited()
    assert "already linked to another account" in tg_client.send_message.call_args.kwargs["text"]
