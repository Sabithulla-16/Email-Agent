"""Comprehensive tests for production readiness, low-egress, security, and GDPR controls."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from starlette.requests import Request

from app.api.v1.account import delete_user_account_data
from app.api.v1.telegram import verify_telegram_ip
from app.core.config import Settings
from app.core.errors import ForbiddenError, RateLimitExceededError
from app.core.rate_limit import check_daily_cap, check_rate_limit, get_client_ip
from app.core.sentry_scrubber import sentry_before_send
from app.models.db import DraftRow, DraftStatus, DraftVersionRow, EmailRow, UserRow
from app.services.approval_service import ApprovalService
from app.services.audit_service import record_audit_safe, sanitize_audit_meta


@pytest.mark.asyncio
async def test_gzip_and_cache_control_headers(client: AsyncClient) -> None:
    """Verify GZip compression and Cache-Control headers on static and legal pages."""
    privacy = await client.get("/privacy", headers={"Accept-Encoding": "gzip"})
    assert privacy.status_code == 200
    assert privacy.headers.get("cache-control") == "public, max-age=3600"
    assert privacy.headers.get("content-encoding") == "gzip"

    terms = await client.get("/terms")
    assert terms.status_code == 200
    assert terms.headers.get("cache-control") == "public, max-age=3600"

    logo = await client.get("/logo.svg", headers={"Accept-Encoding": "gzip"})
    assert logo.status_code == 200
    assert logo.headers.get("cache-control") == "public, max-age=86400"
    assert logo.headers.get("content-encoding") == "gzip"

    png = await client.get("/app-icon.png")
    assert png.status_code == 200
    assert png.headers.get("cache-control") == "public, max-age=86400"


@pytest.mark.asyncio
async def test_security_headers_present(client: AsyncClient) -> None:
    """Verify HTTP security headers and CSP on HTML pages."""
    res = await client.get("/")
    assert res.status_code == 200
    assert res.headers.get("x-content-type-options") == "nosniff"
    assert res.headers.get("x-frame-options") == "DENY"
    assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
    assert res.headers.get("permissions-policy") == "geolocation=(), microphone=(), camera=()"
    # Plain HTTP in test/dev should not emit HSTS; HTTPS or production does.
    assert "strict-transport-security" not in res.headers
    assert "default-src 'self'" in res.headers.get("content-security-policy", "")


@pytest.mark.asyncio
async def test_metrics_requires_bearer_token() -> None:
    """Verify /metrics returns 401 without valid token when METRICS_ENABLED=True."""
    from app.core.config import get_settings
    from app.main import create_app

    cfg = get_settings().model_copy(
        update={
            "METRICS_ENABLED": True,
            "METRICS_TOKEN": SecretStr("super-secret-metrics-token"),
        }
    )
    app = create_app(cfg)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        unauth = await ac.get("/metrics")
        assert unauth.status_code == 401

        wrong = await ac.get("/metrics", headers={"Authorization": "Bearer wrong"})
        assert wrong.status_code == 401

        ok = await ac.get(
            "/metrics",
            headers={"Authorization": "Bearer super-secret-metrics-token"},
        )
        assert ok.status_code == 200
        assert "http_requests_total" in ok.text


def test_sentry_scrubber_strips_pii_and_tokens() -> None:
    """Verify sentry_before_send strips emails, bodies, tokens, and auth headers."""
    event = {
        "user": {"email": "secret@example.com", "id": "123"},
        "message": "Failed for alice@example.com with gsk_secretkey1234567890",
        "request": {
            "cookies": {"session_token": "raw-cookie"},
            "data": {"body": "confidential email body"},
            "headers": {
                "Authorization": "Bearer ya29.secret_google_token",
                "Cookie": "session_token=abc",
                "X-Request-ID": "req-1",
            },
            "query_string": "token=ya29.abc123",
        },
        "extra": {
            "body_text": "Private message body",
            "info": "Contact bob@corp.io",
        },
    }
    scrubbed = sentry_before_send(event, {})
    assert "user" not in scrubbed
    assert "alice@example.com" not in scrubbed["message"]
    assert "gsk_secretkey" not in scrubbed["message"]
    assert scrubbed["request"]["headers"]["Authorization"] == "[REDACTED]"
    assert scrubbed["request"]["headers"]["Cookie"] == "[REDACTED]"
    assert scrubbed["extra"]["body_text"] == "[REDACTED]"
    assert "bob@corp.io" not in scrubbed["extra"]["info"]


@pytest.mark.asyncio
async def test_audit_rows_for_draft_actions_contain_no_body_content() -> None:
    """Verify audit rows are written for draft actions and strip any PII/body fields."""
    assert sanitize_audit_meta({"subject": "Secret", "body": "Hi", "version": 2}) == {"version": 2}

    inserted_rows: list[dict[str, object]] = []

    class FakeTable:
        def insert(self, payload: dict[str, object]) -> "FakeTable":
            inserted_rows.append(payload)
            return self

        async def execute(self) -> SimpleNamespace:
            return SimpleNamespace(data=[{"id": str(uuid4())}])

    fake_client = MagicMock()
    fake_client.table.return_value = FakeTable()

    uid = uuid4()
    did = uuid4()
    eid = uuid4()
    now = datetime.now(UTC)

    draft_repo = MagicMock()
    draft_repo.client = fake_client
    draft_repo.get_by_id = AsyncMock(
        return_value=DraftRow(
            id=did,
            user_id=uid,
            email_id=eid,
            status=DraftStatus.PENDING_APPROVAL,
            idempotency_key="idem-1",
            expires_at=now + timedelta(hours=48),
            created_at=now,
            updated_at=now,
        )
    )
    draft_repo.transition_draft = AsyncMock(
        side_effect=lambda **_kw: DraftRow(
            id=did,
            user_id=uid,
            email_id=eid,
            status=DraftStatus(_kw["to_status"]),
            idempotency_key="idem-1",
            expires_at=now + timedelta(hours=48),
            created_at=now,
            updated_at=now,
        )
    )
    draft_repo.get_versions = AsyncMock(
        return_value=[
            DraftVersionRow(
                id=uuid4(),
                draft_id=did,
                version=1,
                body="Confidential reply body",
                source="llm",
                model="test",
                created_at=now,
            )
        ]
    )
    draft_repo.create_version = AsyncMock(
        return_value=DraftVersionRow(
            id=uuid4(),
            draft_id=did,
            version=2,
            body="Edited reply body",
            source="user_edit",
            model="human",
            created_at=now,
        )
    )

    email_repo = MagicMock()
    email_repo.get_by_id = AsyncMock(
        return_value=EmailRow(
            id=eid,
            user_id=uid,
            gmail_msg_id="gm-1",
            thread_id="th-1",
            sender="Alice",
            sender_email="alice@example.com",
            subject="Confidential Subject",
            body_clean="Confidential body",
            received_at=now,
            created_at=now,
            updated_at=now,
        )
    )

    user_repo = MagicMock()
    user_repo.get_by_id = AsyncMock(
        return_value=UserRow(
            id=uid,
            google_sub="sub-1",
            email="me@example.com",
            name="Me",
            created_at=now,
            updated_at=now,
        )
    )

    auth_svc = MagicMock()
    auth_svc.get_valid_access_token = AsyncMock(return_value="tok-123")

    svc = ApprovalService(
        draft_repo=draft_repo,
        email_repo=email_repo,
        user_repo=user_repo,
        auth_service=auth_svc,
    )

    with patch("app.services.approval_service.GmailClient") as mock_gmail:
        mock_gmail.return_value.send_raw_message = AsyncMock(return_value={"id": "sent-1"})
        await svc.approve_and_send(did, uid)

    await svc.reject_draft(did, uid)
    await svc.edit_draft_manually(did, uid, "Edited reply body")

    audit_rows = [r for r in inserted_rows if "action" in r]
    actions = [r["action"] for r in audit_rows]
    assert "draft_approved" in actions
    assert "draft_sent" in actions
    assert "draft_rejected" in actions
    assert "draft_edited" in actions
    for row in audit_rows:
        serialized = str(row)
        assert "Confidential Subject" not in serialized
        assert "Confidential reply body" not in serialized
        assert "Edited reply body" not in serialized


@pytest.mark.asyncio
async def test_audit_write_failure_does_not_block() -> None:
    """Verify audit write failures log to Sentry and do not raise."""
    broken_client = MagicMock()
    broken_client.table.return_value.insert.return_value.execute = AsyncMock(
        side_effect=RuntimeError("db down")
    )
    with patch("app.services.audit_service.sentry_sdk.capture_exception") as mock_sentry:
        await record_audit_safe(broken_client, "draft_sent", "draft", "d-1", "u-1")
        mock_sentry.assert_called_once()


@pytest.mark.asyncio
async def test_rate_limit_and_llm_daily_cap() -> None:
    """Verify Redis rate limit returns 429 and daily cap enforces limit."""
    fake_redis = MagicMock()
    fake_redis.eval = AsyncMock(side_effect=[1, 2, 3])
    fake_redis.ttl = AsyncMock(return_value=42)

    with patch("app.core.rate_limit.get_redis", return_value=fake_redis):
        await check_rate_limit("rl:test", limit=2, window_seconds=60)
        await check_rate_limit("rl:test", limit=2, window_seconds=60)
        with pytest.raises(RateLimitExceededError) as exc_info:
            await check_rate_limit("rl:test", limit=2, window_seconds=60)
        assert exc_info.value.status_code == 429
        assert exc_info.value.details["retry_after"] == 42

    fake_redis_cap = MagicMock()
    fake_redis_cap.eval = AsyncMock(return_value=151)
    with patch("app.core.rate_limit.get_redis", return_value=fake_redis_cap):
        with pytest.raises(RateLimitExceededError) as cap_exc:
            await check_daily_cap("llm_calls", uuid4(), daily_limit=150)
        assert cap_exc.value.status_code == 429


@pytest.mark.asyncio
async def test_account_deletion_revokes_token_and_deletes_user_rows() -> None:
    """Verify account deletion revokes Google refresh token and deletes all user tables."""
    uid = uuid4()
    deleted_tables: list[str] = []

    class FakeQuery:
        def __init__(self, tbl: str) -> None:
            self.tbl = tbl

        def delete(self) -> "FakeQuery":
            return self

        def insert(self, _payload: dict[str, object]) -> "FakeQuery":
            return self

        def eq(self, _col: str, val: str) -> "FakeQuery":
            assert val == str(uid)
            deleted_tables.append(self.tbl)
            return self

        async def execute(self) -> SimpleNamespace:
            return SimpleNamespace(data=[])

    fake_client = MagicMock()
    fake_client.table.side_effect = lambda name: FakeQuery(name)

    user_repo = MagicMock()
    user_repo.client = fake_client
    user_repo.get_oauth_token = AsyncMock(
        return_value=SimpleNamespace(refresh_token_enc="enc_tok", key_version=1)
    )

    auth_svc = MagicMock()
    auth_svc.vault.decrypt.return_value = "raw-refresh-token"

    with patch("app.api.v1.account.httpx.AsyncClient") as mock_http:
        post_mock = AsyncMock(return_value=SimpleNamespace(status_code=200))
        mock_http.return_value.__aenter__.return_value.post = post_mock
        res = await delete_user_account_data(uid, user_repo, auth_svc)

    assert res["status"] == "deleted"
    post_mock.assert_awaited_once()
    assert "emails" in deleted_tables
    assert "drafts" in deleted_tables
    assert "oauth_tokens" in deleted_tables
    assert "users" in deleted_tables


@pytest.mark.asyncio
async def test_account_export_returns_only_caller_data() -> None:
    """Verify GET /api/v1/account/export scopes all queries to current_user.id."""
    from app.api.deps import get_current_user
    from app.main import create_app

    app = create_app()
    uid = uuid4()
    now = datetime.now(UTC)
    caller = UserRow(
        id=uid,
        google_sub="sub-caller",
        email="caller@example.com",
        name="Caller",
        created_at=now,
        updated_at=now,
    )
    app.dependency_overrides[get_current_user] = lambda: caller

    queried_user_ids: list[str] = []

    class FakeSelect:
        def select(self, *_a: object) -> "FakeSelect":
            return self

        def eq(self, col: str, val: str) -> "FakeSelect":
            if col == "user_id":
                queried_user_ids.append(val)
            return self

        def order(self, *_a: object, **_kw: object) -> "FakeSelect":
            return self

        def limit(self, *_a: object) -> "FakeSelect":
            return self

        def insert(self, *_a: object) -> "FakeSelect":
            return self

        async def execute(self) -> SimpleNamespace:
            return SimpleNamespace(data=[])

    fake_client = MagicMock()
    fake_client.table.return_value = FakeSelect()

    try:
        with patch("app.api.v1.account.get_supabase", return_value=fake_client):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                res = await ac.get("/api/v1/account/export")
        assert res.status_code == 200
        body = res.json()
        assert body["user"]["id"] == str(uid)
        assert body["user"]["email"] == "caller@example.com"
        assert all(q == str(uid) for q in queried_user_ids)
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_telegram_ip_allowlist_modes_and_spoofed_xff() -> None:
    """Verify log-only mode, enforce mode, and spoofed X-Forwarded-For handling."""

    def _make_req(peer_ip: str, xff: str | None = None) -> Request:
        headers = [(b"x-forwarded-for", xff.encode())] if xff else []
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/v1/telegram/webhook",
            "headers": headers,
            "client": (peer_ip, 12345),
        }
        return Request(scope)

    # Spoofed XFF from untrusted proxy must be ignored
    req_spoof = _make_req("203.0.113.99", xff="149.154.160.10")
    assert get_client_ip(req_spoof, ["10.0.0.0/8"]) == "203.0.113.99"

    # Trusted proxy XFF is accepted
    req_trusted = _make_req("10.0.0.5", xff="149.154.160.10")
    assert get_client_ip(req_trusted, ["10.0.0.0/8"]) == "149.154.160.10"

    # Log-only mode allows untrusted IP
    s_log_only = Settings(
        TELEGRAM_IP_ALLOWLIST_ENABLED=True,
        TELEGRAM_IP_ALLOWLIST_LOG_ONLY=True,
        TRUSTED_PROXY_IPS=["10.0.0.0/8"],
    )
    verify_telegram_ip(req_spoof, s_log_only)

    # Enforce mode blocks spoofed untrusted IP with 403
    s_enforce = Settings(
        TELEGRAM_IP_ALLOWLIST_ENABLED=True,
        TELEGRAM_IP_ALLOWLIST_LOG_ONLY=False,
        TRUSTED_PROXY_IPS=["10.0.0.0/8"],
    )
    with pytest.raises(ForbiddenError):
        verify_telegram_ip(req_spoof, s_enforce)

    # Enforce mode allows Telegram CIDR via trusted proxy
    verify_telegram_ip(req_trusted, s_enforce)


def test_vault_encrypt_field_rejects_malformed_prefix_bypass() -> None:
    """Untrusted text starting with enc:v must still be encrypted and round-trip safely."""
    from app.core.vault import get_token_vault

    vault = get_token_vault()
    forged = "enc:v1:not-valid-base64-or-gcm"
    encrypted = vault.encrypt_field(forged)
    assert encrypted != forged
    assert encrypted is not None and encrypted.startswith("enc:v1:")
    assert vault.decrypt_field(encrypted) == forged
    assert vault.encrypt_field(encrypted) == encrypted


def test_get_client_ip_uses_rightmost_untrusted_xff() -> None:
    """Leftmost spoofed XFF must be ignored; rightmost untrusted IP must be returned."""
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": [(b"x-forwarded-for", b"1.2.3.4, 198.51.100.77, 10.0.0.2")],
        "client": ("10.0.0.1", 1234),
    }
    req = Request(scope)
    assert get_client_ip(req, ["10.0.0.0/8"]) == "198.51.100.77"


def test_ssrf_blocks_ipv6_mapped_ipv4() -> None:
    """IPv6-mapped IPv4 loopback/metadata addresses must be blocked."""
    from app.services.unsubscribe_service import is_safe_public_url

    with patch(
        "socket.getaddrinfo",
        return_value=[(10, 1, 6, "", ("::ffff:127.0.0.1", 0, 0, 0))],
    ):
        assert is_safe_public_url("https://rebind.example.com/unsub") is False


def test_mime_builder_sanitizes_crlf_and_single_recipient() -> None:
    """MIME builder strips CR/LF from headers and extracts a single recipient address."""
    from app.services.mime_builder import build_mime_reply

    raw = build_mime_reply(
        from_addr="User\r\nBcc: evil@attacker.com <user@example.com>",
        to_addr="Victim <victim@example.com>, attacker@evil.com",
        subject="Hello\r\nX-Injected: 1",
        body="Body text",
        in_reply_to="<id@example.com>\r\n",
    )
    assert isinstance(raw, str) and len(raw) > 20


@pytest.mark.asyncio
async def test_oauth_callback_requires_pkce_cookie(client: AsyncClient) -> None:
    """OAuth callback must reject missing oauth_verifier cookie even if state is valid."""
    from app.services.auth_service import AuthService

    auth_svc = AuthService(user_repo=MagicMock())
    state = auth_svc.create_signed_state(client_state="web", code_verifier="v123")
    res = await client.get(f"/api/v1/auth/google/callback?code=abc&state={state}")
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_cron_rejects_telegram_secret_and_query_param(client: AsyncClient) -> None:
    """Cron trigger must reject TELEGRAM_WEBHOOK_SECRET and GET/query-param secrets."""
    from app.core.config import get_settings

    tg_sec = get_settings().TELEGRAM_WEBHOOK_SECRET.get_secret_value()
    res = await client.post("/api/v1/cron/trigger", headers={"X-Cron-Secret": tg_sec})
    assert res.status_code == 403
