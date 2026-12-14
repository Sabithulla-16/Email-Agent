"""WP-1 tests: GDPR account data export, decryption, schema validation, rate limit & cap."""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.vault import TokenVault
from app.main import create_app
from app.models.db import UserRow
from tests.schema_validator import SchemaCheckedClient, load_migration_schema


def test_schema_validator_rejects_bogus_column() -> None:
    """Prove the migration-backed fake fails if a non-existent column is selected."""
    client = SchemaCheckedClient()
    with pytest.raises(AssertionError, match="telegram_chat_id"):
        client.table("telegram_links").select("telegram_chat_id,is_active,created_at")
    with pytest.raises(AssertionError, match="name"):
        client.table("rules").select("id,name,condition")


def test_migration_schema_contains_expected_tables() -> None:
    """Ensure parser extracted core tables and columns from migrations."""
    schema = load_migration_schema()
    assert {"chat_id", "is_active", "linked_at"}.issubset(schema["telegram_links"])
    assert {"condition", "action", "trust_level", "enabled"}.issubset(schema["rules"])
    assert {"sender", "sender_email", "subject"}.issubset(schema["emails"])


@pytest.mark.asyncio
async def test_export_decrypts_emails_and_isolates_user_data() -> None:
    """Export returns 200 with decrypted caller-only data, no secrets, and PII-free audit."""
    from app.api.deps import get_current_user

    vault = TokenVault(
        Settings(
            TOKEN_ENCRYPTION_KEY="test-aes-key-32-characters-exact",
            TOKEN_KEY_VERSION=1,
        )
    )
    caller_id = uuid4()
    other_id = uuid4()
    now = datetime.now(UTC)
    caller = UserRow(
        id=caller_id,
        google_sub="sub-caller",
        email="caller@example.com",
        name="Caller",
        created_at=now,
        updated_at=now,
    )

    fake_client = SchemaCheckedClient(
        table_data={
            "emails": [
                {
                    "id": str(uuid4()),
                    "user_id": str(caller_id),
                    "gmail_msg_id": "msg-1",
                    "thread_id": "thr-1",
                    "sender": vault.encrypt_field("Alice Example"),
                    "sender_email": vault.encrypt_field("alice@example.com"),
                    "subject": vault.encrypt_field("Quarterly Update"),
                    "received_at": now.isoformat(),
                    "labels": ["INBOX"],
                },
                {
                    "id": str(uuid4()),
                    "user_id": str(other_id),
                    "gmail_msg_id": "msg-other",
                    "thread_id": "thr-other",
                    "sender": vault.encrypt_field("Bob Secret"),
                    "sender_email": vault.encrypt_field("bob@other.com"),
                    "subject": vault.encrypt_field("Other User Mail"),
                    "received_at": now.isoformat(),
                    "labels": ["INBOX"],
                },
            ],
            "drafts": [
                {
                    "id": str(uuid4()),
                    "user_id": str(caller_id),
                    "email_id": str(uuid4()),
                    "status": "pending_approval",
                    "created_at": now.isoformat(),
                    "updated_at": now.isoformat(),
                }
            ],
            "rules": [
                {
                    "id": str(uuid4()),
                    "user_id": str(caller_id),
                    "condition": {"sender_domain": "example.com"},
                    "action": {"label": "VIP"},
                    "trust_level": "suggest",
                    "enabled": True,
                    "created_at": now.isoformat(),
                }
            ],
            "telegram_links": [
                {
                    "user_id": str(caller_id),
                    "chat_id": 123456789,
                    "is_active": True,
                    "linked_at": now.isoformat(),
                }
            ],
        }
    )

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: caller

    try:
        with (
            patch("app.api.v1.account.get_supabase", return_value=fake_client),
            patch("app.db.repos.email_repo.get_token_vault", return_value=vault),
            patch("app.core.rate_limit.get_redis", return_value=None),
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                res = await ac.get("/api/v1/account/export")

        assert res.status_code == 200
        body = res.json()
        assert body["user"]["id"] == str(caller_id)
        assert body["user"]["email"] == "caller@example.com"
        assert "oauth_tokens" not in body
        assert "sessions" not in body
        assert "callback_tokens" not in body
        assert "google_sub" not in body["user"]

        # Emails decrypted & scoped to caller only
        assert len(body["emails"]) == 1
        assert body["emails"][0]["sender"] == "Alice Example"
        assert body["emails"][0]["sender_email"] == "alice@example.com"
        assert body["emails"][0]["subject"] == "Quarterly Update"
        assert not body["emails"][0]["subject"].startswith("enc:")

        # Rules & Telegram links use real schema columns
        assert len(body["rules"]) == 1
        assert body["rules"][0]["trust_level"] == "suggest"
        assert body["rules"][0]["enabled"] is True
        assert len(body["telegram_links"]) == 1
        assert body["telegram_links"][0]["chat_id"] == 123456789

        # Cross-user check
        assert all(q == str(caller_id) for q in fake_client.queried_user_ids)

        # Audit row written with no PII
        assert len(fake_client.audit_rows) == 1
        audit = fake_client.audit_rows[0]
        assert audit["action"] == "data_exported"
        assert "alice@example.com" not in str(audit)
        assert "Quarterly Update" not in str(audit)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_export_rate_limited_to_one_per_hour() -> None:
    """Second export within 1 hour returns 429."""
    from app.api.deps import get_current_user

    caller_id = uuid4()
    now = datetime.now(UTC)
    caller = UserRow(
        id=caller_id,
        google_sub="sub-rl",
        email="rl@example.com",
        name="RL",
        created_at=now,
        updated_at=now,
    )
    fake_client = SchemaCheckedClient()
    fake_redis = AsyncMock()
    fake_redis.incr = AsyncMock(side_effect=[1, 2])
    fake_redis.expire = AsyncMock(return_value=True)
    fake_redis.ttl = AsyncMock(return_value=3599)

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: caller

    try:
        with (
            patch("app.api.v1.account.get_supabase", return_value=fake_client),
            patch("app.core.rate_limit.get_redis", return_value=fake_redis),
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                r1 = await ac.get("/api/v1/account/export")
                r2 = await ac.get("/api/v1/account/export")
        assert r1.status_code == 200
        assert r2.status_code == 429
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_export_enforces_size_cap() -> None:
    """Export truncates emails and marks truncated=True when exceeding MAX_EXPORT_BYTES."""
    from app.api.deps import get_current_user

    vault = TokenVault(
        Settings(
            TOKEN_ENCRYPTION_KEY="test-aes-key-32-characters-exact",
            TOKEN_KEY_VERSION=1,
        )
    )
    caller_id = uuid4()
    now = datetime.now(UTC)
    caller = UserRow(
        id=caller_id,
        google_sub="sub-cap",
        email="cap@example.com",
        name="Cap",
        created_at=now,
        updated_at=now,
    )
    fake_client = SchemaCheckedClient(
        table_data={
            "emails": [
                {
                    "id": str(uuid4()),
                    "user_id": str(caller_id),
                    "gmail_msg_id": f"m-{i}",
                    "thread_id": f"t-{i}",
                    "sender": vault.encrypt_field("Sender"),
                    "sender_email": vault.encrypt_field("s@example.com"),
                    "subject": vault.encrypt_field("A" * 200),
                    "received_at": now.isoformat(),
                    "labels": [],
                }
                for i in range(5)
            ]
        }
    )

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: caller

    try:
        with (
            patch("app.api.v1.account.get_supabase", return_value=fake_client),
            patch("app.api.v1.account.MAX_EXPORT_BYTES", 600),
            patch("app.db.repos.email_repo.get_token_vault", return_value=vault),
            patch("app.core.rate_limit.get_redis", return_value=None),
        ):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                res = await ac.get("/api/v1/account/export")
        assert res.status_code == 200
        body = res.json()
        assert body["truncated"] is True
        assert len(body["emails"]) < 5
    finally:
        app.dependency_overrides.pop(get_current_user, None)
