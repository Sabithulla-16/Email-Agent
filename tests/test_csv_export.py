"""Tests for lightweight CSV export service, Telegram sendDocument, and API ?format=csv."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.vault import TokenVault
from app.services.export_service import build_user_export_csv
from app.services.telegram_client import TelegramClient


@pytest.mark.asyncio
async def test_build_user_export_csv_decrypts_and_prevents_formula_injection(monkeypatch) -> None:
    vault = TokenVault(
        Settings(
            ENVIRONMENT="test",
            APP_SECRET_KEY="a" * 40,
            TOKEN_ENCRYPTION_KEY="k" * 32,
        )
    )
    monkeypatch.setattr("app.db.repos.email_repo.get_token_vault", lambda: vault)

    uid = uuid4()
    emails_q = MagicMock()
    emails_q.select.return_value = emails_q
    emails_q.eq.return_value = emails_q
    emails_q.order.return_value = emails_q
    emails_q.limit.return_value = emails_q
    emails_q.execute = AsyncMock(
        return_value=MagicMock(
            data=[
                {
                    "id": str(uuid4()),
                    "sender": vault.encrypt_field("=EVIL()"),
                    "sender_email": vault.encrypt_field("alice@example.com"),
                    "subject": vault.encrypt_field("+1234 Invoice"),
                    "snippet": vault.encrypt_field("Hello world"),
                    "received_at": "2026-12-17T10:00:00+00:00",
                    "labels": ["INBOX", "UNREAD"],
                }
            ]
        )
    )

    client = MagicMock()
    client.table.return_value = emails_q

    with patch(
        "app.services.export_service.record_audit_safe", new_callable=AsyncMock
    ) as mock_audit:
        csv_bytes, count, truncated = await build_user_export_csv(client, uid)

    assert count == 1
    assert truncated is False
    text = csv_bytes.decode("utf-8-sig")
    assert "received_at,sender,sender_email,subject,labels,snippet" in text
    assert "'=EVIL()" in text
    assert "'+1234 Invoice" in text
    mock_audit.assert_awaited_once()


@pytest.mark.asyncio
async def test_telegram_client_send_document_uploads_csv() -> None:
    tg = TelegramClient(bot_token="123:abc")
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {"ok": True, "result": {"message_id": 77}}

    with patch("app.services.telegram_client.httpx.AsyncClient") as mock_http_cls:
        mock_post = AsyncMock(return_value=fake_resp)
        mock_http_cls.return_value.__aenter__.return_value.post = mock_post
        res = await tg.send_document(
            chat_id=999,
            document_bytes=b"a,b\n1,2\n",
            filename="email_report.csv",
            caption="Report",
        )

    assert res == {"message_id": 77}
    assert "sendDocument" in mock_post.call_args.args[0]
