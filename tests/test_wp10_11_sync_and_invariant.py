"""WP-10 & WP-11 tests: paginated initial sync (beyond 50 cap) and auto-send invariant audit."""

import base64
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.vault import TokenVault
from app.models.db import EmailRow, SyncStateRow, TelegramLinkRow, UserRow
from app.services.scheduled_email_service import ScheduledEmailService
from app.services.sync_service import SyncService
from app.services.telegram_service import TelegramService
from app.services.unsubscribe_service import UnsubscribeService

ROOT = Path(__file__).resolve().parent.parent


def _make_raw_gmail_msg(idx: int) -> dict[str, object]:
    body_b64 = base64.urlsafe_b64encode(f"Body {idx}".encode()).decode()
    return {
        "id": f"gm-{idx}",
        "threadId": f"thr-{idx}",
        "historyId": str(1000 + idx),
        "labelIds": ["INBOX"],
        "snippet": f"Snippet {idx}",
        "payload": {
            "headers": [
                {"name": "From", "value": f"Sender {idx} <s{idx}@example.com>"},
                {"name": "Subject", "value": f"Subject {idx}"},
                {"name": "Date", "value": "Mon, 14 Dec 2026 10:00:00 +0000"},
            ],
            "mimeType": "text/plain",
            "body": {"data": body_b64},
        },
    }


@pytest.mark.asyncio
async def test_initial_sync_paginates_beyond_50_messages() -> None:
    """Initial sync follows nextPageToken across pages and imports >50 messages."""
    uid = uuid4()
    now = datetime.now(UTC)
    user = UserRow(
        id=uid,
        google_sub="sub-sync",
        email="u@example.com",
        name="User",
        created_at=now,
        updated_at=now,
    )
    user_repo = MagicMock()
    user_repo.get_by_id = AsyncMock(return_value=user)
    user_repo.acquire_sync_lock = AsyncMock(return_value=True)
    user_repo.release_sync_lock = AsyncMock()
    user_repo.get_sync_state = AsyncMock(
        return_value=SyncStateRow(user_id=uid, created_at=now, updated_at=now)
    )
    user_repo.update_sync_progress = AsyncMock()

    email_repo = MagicMock()
    email_repo.get_by_gmail_msg_id = AsyncMock(return_value=None)
    email_repo.upsert_email = AsyncMock()

    auth_svc = MagicMock()
    auth_svc.get_valid_access_token = AsyncMock(return_value="tok")

    settings = Settings(ENVIRONMENT="test", SYNC_MAX_RESULTS=50, SYNC_DAILY_CAP=120)
    svc = SyncService(
        user_repo=user_repo,
        email_repo=email_repo,
        auth_service=auth_svc,
        settings=settings,
    )

    page1 = {"messages": [{"id": f"gm-{i}"} for i in range(50)], "nextPageToken": "p2"}
    page2 = {"messages": [{"id": f"gm-{i}"} for i in range(50, 75)]}

    mock_gmail = MagicMock()
    mock_gmail.list_messages = AsyncMock(side_effect=[page1, page2])
    mock_gmail.get_message = AsyncMock(
        side_effect=lambda mid: _make_raw_gmail_msg(int(mid.split("-")[1]))
    )

    with (
        patch("app.services.sync_service.check_daily_cap", new_callable=AsyncMock),
        patch("app.services.sync_service.GmailClient", return_value=mock_gmail),
    ):
        res = await svc.sync_user_emails(uid)

    assert res["synced"] == 75
    assert res["history_id"] == "1074"
    assert mock_gmail.list_messages.await_count == 2


@pytest.mark.asyncio
async def test_initial_sync_logs_truncation_at_daily_cap() -> None:
    """When messages exceed SYNC_DAILY_CAP, sync stops at cap and logs truncation."""
    uid = uuid4()
    now = datetime.now(UTC)
    user = UserRow(
        id=uid,
        google_sub="sub-cap",
        email="cap@example.com",
        name="Cap",
        created_at=now,
        updated_at=now,
    )
    user_repo = MagicMock()
    user_repo.get_by_id = AsyncMock(return_value=user)
    user_repo.acquire_sync_lock = AsyncMock(return_value=True)
    user_repo.release_sync_lock = AsyncMock()
    user_repo.get_sync_state = AsyncMock(
        return_value=SyncStateRow(user_id=uid, created_at=now, updated_at=now)
    )
    user_repo.update_sync_progress = AsyncMock()

    email_repo = MagicMock()
    email_repo.get_by_gmail_msg_id = AsyncMock(return_value=None)
    email_repo.upsert_email = AsyncMock()

    auth_svc = MagicMock()
    auth_svc.get_valid_access_token = AsyncMock(return_value="tok")

    settings = Settings(ENVIRONMENT="test", SYNC_MAX_RESULTS=50, SYNC_DAILY_CAP=60)
    svc = SyncService(
        user_repo=user_repo,
        email_repo=email_repo,
        auth_service=auth_svc,
        settings=settings,
    )

    page1 = {"messages": [{"id": f"gm-{i}"} for i in range(50)], "nextPageToken": "p2"}
    page2 = {"messages": [{"id": f"gm-{i}"} for i in range(50, 60)], "nextPageToken": "p3"}

    mock_gmail = MagicMock()
    mock_gmail.list_messages = AsyncMock(side_effect=[page1, page2])
    mock_gmail.get_message = AsyncMock(
        side_effect=lambda mid: _make_raw_gmail_msg(int(mid.split("-")[1]))
    )

    with (
        patch("app.services.sync_service.check_daily_cap", new_callable=AsyncMock),
        patch("app.services.sync_service.GmailClient", return_value=mock_gmail),
        patch("app.services.sync_service.logger") as mock_logger,
    ):
        res = await svc.sync_user_emails(uid)

    assert res["synced"] == 60
    assert res["history_id"] == "1059"
    assert any(c.args[0] == "sync_truncated_by_cap" for c in mock_logger.warning.call_args_list)


@pytest.mark.asyncio
async def test_scheduled_send_and_unsubscribe_emit_email_sent_audit() -> None:
    """Both scheduled email dispatch and mailto unsubscribe emit PII-free email_sent audit."""
    vault = TokenVault(
        Settings(TOKEN_ENCRYPTION_KEY="test-aes-key-32-characters-exact", TOKEN_KEY_VERSION=1)
    )
    uid = uuid4()
    sched_id = uuid4()
    now = datetime.now(UTC)

    audit_rows: list[dict[str, object]] = []

    class FakeTable:
        def __init__(self, name: str) -> None:
            self.name = name
            self._op = ""
            self._payload: dict[str, object] = {}

        def select(self, *_a: object) -> "FakeTable":
            self._op = "select"
            return self

        def update(self, payload: dict[str, object]) -> "FakeTable":
            self._op = "update"
            self._payload = payload
            return self

        def insert(self, payload: dict[str, object]) -> "FakeTable":
            self._op = "insert"
            self._payload = payload
            return self

        def eq(self, *_a: object) -> "FakeTable":
            return self

        def lte(self, *_a: object) -> "FakeTable":
            return self

        def order(self, *_a: object, **_kw: object) -> "FakeTable":
            return self

        def limit(self, *_a: object) -> "FakeTable":
            return self

        async def execute(self) -> SimpleNamespace:
            if self._op == "insert" and self.name == "audit_log":
                audit_rows.append(self._payload)
                return SimpleNamespace(data=[self._payload])
            if self._op == "select" and self.name == "scheduled_emails":
                return SimpleNamespace(
                    data=[
                        {
                            "id": str(sched_id),
                            "user_id": str(uid),
                            "recipient_enc": vault.encrypt_field("to@example.com"),
                            "subject_enc": vault.encrypt_field("Secret Subject"),
                            "body_enc": vault.encrypt_field("Secret Body"),
                            "scheduled_at": (now - timedelta(minutes=1)).isoformat(),
                            "status": "pending",
                        }
                    ]
                )
            return SimpleNamespace(data=[{"id": str(sched_id)}])

    fake_client = MagicMock()
    fake_client.table.side_effect = FakeTable

    user = UserRow(
        id=uid,
        google_sub="sub-s",
        email="me@example.com",
        name="Me",
        created_at=now,
        updated_at=now,
    )
    sched_svc = ScheduledEmailService(
        client=fake_client,
        settings=Settings(ENVIRONMENT="test"),
        vault=vault,
    )

    with (
        patch("app.services.scheduled_email_service.UserRepo") as mock_ur_cls,
        patch("app.services.scheduled_email_service.AuthService") as mock_as_cls,
        patch("app.services.scheduled_email_service.TelegramRepo") as mock_tr_cls,
        patch("app.services.scheduled_email_service.GmailClient") as mock_gm_cls,
    ):
        mock_ur_cls.return_value.get_by_id = AsyncMock(return_value=user)
        mock_as_cls.return_value.get_valid_access_token = AsyncMock(return_value="tok")
        mock_tr_cls.return_value.get_link_by_user_id = AsyncMock(return_value=None)
        mock_gm_cls.return_value.send_raw_message = AsyncMock(return_value={"id": "gm-sent-1"})
        res = await sched_svc.dispatch_due_scheduled_emails()

    assert res["sent"] == 1
    assert any(r["action"] == "email_sent" and r["entity"] == "scheduled_email" for r in audit_rows)
    assert "Secret Subject" not in str(audit_rows)

    # Mailto unsubscribe audit
    email = EmailRow(
        id=uuid4(),
        user_id=uid,
        gmail_msg_id="m-u",
        thread_id="t-u",
        sender="News",
        sender_email="news@example.com",
        subject="Deal",
        received_at=now,
        body_clean="body",
        list_unsubscribe="<mailto:unsub@example.com>",
        labels=["INBOX"],
        created_at=now,
        updated_at=now,
    )
    email_repo = MagicMock()
    email_repo.client = fake_client
    email_repo.get_by_id = AsyncMock(return_value=email)
    email_repo.list_newsletters_by_user = AsyncMock(return_value=[])
    auth_service = MagicMock()
    auth_service.get_valid_access_token = AsyncMock(return_value="tok")
    auth_service.user_repo = MagicMock()
    auth_service.user_repo.get_by_id = AsyncMock(return_value=user)

    unsub_svc = UnsubscribeService(email_repo=email_repo, auth_service=auth_service)
    with patch("app.services.unsubscribe_service.GmailClient") as mock_gm_u:
        mock_gm_u.return_value.send_raw_message = AsyncMock(return_value={"id": "gm-u-1"})
        mock_gm_u.return_value.archive_message = AsyncMock()
        await unsub_svc.unsubscribe_and_archive(uid, email.id)

    assert any(r["action"] == "email_sent" and r["entity"] == "unsubscribe" for r in audit_rows)


@pytest.mark.asyncio
async def test_telegram_help_and_docs_disclose_auto_sends() -> None:
    """Telegram /help and docs disclose that /schedule and /unsubscribe send automatically."""
    now = datetime.now(UTC)
    uid = uuid4()
    tg_repo = MagicMock()
    tg_repo.get_link_by_chat_id = AsyncMock(
        return_value=TelegramLinkRow(
            user_id=uid,
            chat_id=123,
            is_active=True,
            linked_at=now,
            updated_at=now,
        )
    )
    user_repo = MagicMock()
    user_repo.get_by_id = AsyncMock(
        return_value=UserRow(
            id=uid,
            google_sub="sub-h",
            email="h@example.com",
            prefs={"groq_api_key_encrypted": "enc:v1:abc"},
            created_at=now,
            updated_at=now,
        )
    )
    tg_client = MagicMock()
    tg_client.send_message = AsyncMock()

    svc = TelegramService(
        telegram_repo=tg_repo,
        user_repo=user_repo,
        email_repo=MagicMock(),
        draft_repo=MagicMock(),
        approval_service=MagicMock(),
        notification_service=MagicMock(),
        telegram_client=tg_client,
        settings=Settings(ENVIRONMENT="test"),
    )
    await svc._handle_command(123, "/help")
    help_text = tg_client.send_message.call_args.kwargs["text"]
    assert "sends automatically" in help_text
    assert "sends unsubscribe request automatically" in help_text

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "NEVER auto-sends AI-generated reply drafts" in readme
    decisions = (ROOT / "docs" / "DECISIONS.md").read_text(encoding="utf-8")
    assert "Option A" in decisions
