"""Hardening tests for OAuth replay protection, clock skew, refresh rotation, and TokenVault."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.errors import ValidationError
from app.core.vault import TokenVault, TokenVaultError
from app.models.db import OAuthStatus, OAuthTokenRow
from app.services.auth_service import AuthService


def _settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "ENVIRONMENT": "test",
        "APP_SECRET_KEY": "a" * 40,
        "TOKEN_ENCRYPTION_KEY": "k" * 32,
        "TOKEN_KEY_VERSION": 1,
        "TOKEN_INDEX_KEY": "i" * 32,
        "GOOGLE_CLIENT_ID": "cid",
        "GOOGLE_CLIENT_SECRET": "csec",
        "GOOGLE_REDIRECT_URI": "http://localhost:8000/api/v1/auth/google/callback",
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def test_vault_rejects_tampered_ciphertext_invalid_tag() -> None:
    vault = TokenVault(_settings())
    ct, ver = vault.encrypt("super-secret-refresh-token")
    raw = bytearray(base64.b64decode(ct))
    raw[-1] ^= 0xFF  # flip bit in AES-GCM auth tag
    tampered = base64.b64encode(bytes(raw)).decode("ascii")
    with pytest.raises(TokenVaultError, match="Failed to decrypt"):
        vault.decrypt(tampered, key_version=ver)


def test_vault_rejects_unknown_key_version_and_short_index_key() -> None:
    vault = TokenVault(_settings())
    ct, _ = vault.encrypt("secret")
    with pytest.raises(TokenVaultError, match="not configured"):
        vault.decrypt(ct, key_version=99)
    with pytest.raises(TokenVaultError, match="not loaded"):
        vault.encrypt("secret", key_version=99)
    with pytest.raises(TokenVaultError, match="TOKEN_INDEX_KEY"):
        TokenVault(_settings(TOKEN_INDEX_KEY="short"))


def test_vault_blind_index_independent_of_encryption_key_rotation() -> None:
    v1 = TokenVault(_settings(TOKEN_ENCRYPTION_KEY="k" * 32, TOKEN_KEY_VERSION=1))
    v2 = TokenVault(
        _settings(
            TOKEN_ENCRYPTION_KEY="m" * 32,
            TOKEN_KEY_VERSION=2,
            TOKEN_SECONDARY_KEYS={1: "k" * 32},
        )
    )
    assert v1.blind_index("Alice@Example.com") == v2.blind_index("alice@example.com")


@pytest.mark.asyncio
async def test_oauth_state_rejects_future_timestamp_and_replay() -> None:
    cfg = _settings()
    svc = AuthService(user_repo=MagicMock(), settings=cfg, vault=TokenVault(cfg))

    # 1. Future timestamp beyond clock skew
    future_ts = str(int(time.time()) + 300)
    raw = f"{future_ts}:nonce123:web:"
    sig = hmac.new(b"a" * 40, raw.encode(), hashlib.sha256).hexdigest()
    with pytest.raises(ValidationError, match="future timestamp"):
        await svc.consume_signed_state(f"{raw}:{sig}")

    # 2. Replay protection via one-time nonce consumption
    state = svc.create_signed_state(client_state="web", code_verifier="verifier-xyz")
    fake_redis = MagicMock()
    fake_redis.set = AsyncMock(side_effect=[True, False])
    with patch("app.services.auth_service.get_redis", return_value=fake_redis):
        client_state, verifier = await svc.consume_signed_state(state)
        assert client_state == "web"
        assert verifier == "verifier-xyz"
        with pytest.raises(ValidationError, match="already been used"):
            await svc.consume_signed_state(state)


@pytest.mark.asyncio
async def test_telegram_link_token_rejects_future_timestamp_and_replay() -> None:
    cfg = _settings()
    svc = AuthService(user_repo=MagicMock(), settings=cfg, vault=TokenVault(cfg))

    future_ts = str(int(time.time()) + 300)
    raw = f"{future_ts}:nonceabc:12345"
    sig = hmac.new(b"a" * 40, raw.encode(), hashlib.sha256).hexdigest()
    with pytest.raises(ValidationError, match="future timestamp"):
        await svc.consume_telegram_link_token(f"{raw}:{sig}")

    tok = svc.create_telegram_link_token(12345)
    fake_redis = MagicMock()
    fake_redis.set = AsyncMock(side_effect=[True, False])
    with patch("app.services.auth_service.get_redis", return_value=fake_redis):
        assert await svc.consume_telegram_link_token(tok) == 12345
        with pytest.raises(ValidationError, match="already been used"):
            await svc.consume_telegram_link_token(tok)


@pytest.mark.asyncio
async def test_refresh_token_rotation_is_persisted() -> None:
    cfg = _settings()
    vault = TokenVault(cfg)
    uid = uuid4()
    enc_old, ver = vault.encrypt("old-refresh")

    user_repo = MagicMock()
    user_repo.get_oauth_token = AsyncMock(
        return_value=OAuthTokenRow(
            user_id=uid,
            refresh_token_enc=enc_old,
            key_version=ver,
            scopes=["https://www.googleapis.com/auth/gmail.modify"],
            status=OAuthStatus.ACTIVE,
            created_at=datetime.now(UTC),
            updated_at=datetime.now(UTC),
        )
    )
    user_repo.upsert_oauth_token = AsyncMock()
    user_repo.update_token_status = AsyncMock()

    svc = AuthService(user_repo=user_repo, settings=cfg, vault=vault)

    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.json.return_value = {
        "access_token": "ya29.new-access",
        "expires_in": 3600,
        "refresh_token": "new-rotated-refresh",
    }

    with (
        patch("app.services.auth_service.get_redis", return_value=None),
        patch("app.services.auth_service.httpx.AsyncClient") as mock_http_cls,
    ):
        mock_http_cls.return_value.__aenter__.return_value.post = AsyncMock(return_value=fake_resp)
        token = await svc.get_valid_access_token(uid)

    assert token == "ya29.new-access"
    user_repo.upsert_oauth_token.assert_awaited_once()
    upserted = user_repo.upsert_oauth_token.call_args.args[0]
    assert vault.decrypt(upserted.refresh_token_enc, upserted.key_version) == "new-rotated-refresh"


@pytest.mark.asyncio
async def test_upsert_user_preserves_existing_prefs_and_groq_key_on_relogin() -> None:
    from app.db.repos.user_repo import UserRepo
    from app.models.db import UserCreate, UserRow

    cfg = _settings()
    vault = TokenVault(cfg)
    uid = uuid4()
    now = datetime.now(UTC)
    existing_user = UserRow(
        id=uid,
        google_sub="sub-123",
        email="user@example.com",
        name="Old Name",
        prefs={
            "tone": "formal",
            "signature": "Best, User",
            "groq_api_key_encrypted": "enc:v1:abc",
        },
        created_at=now,
        updated_at=now,
    )

    repo = UserRepo(client=MagicMock(), vault=vault)
    repo.get_by_google_sub = AsyncMock(return_value=existing_user)  # type: ignore[method-assign]
    repo.update_user = AsyncMock(return_value=existing_user)  # type: ignore[method-assign]

    res = await repo.upsert_user(
        UserCreate(google_sub="sub-123", email="user@example.com", name="New Name")
    )
    assert res.prefs["groq_api_key_encrypted"] == "enc:v1:abc"
    repo.update_user.assert_awaited_once()
    update_arg = repo.update_user.call_args.args[1]
    assert "prefs" not in update_arg.model_dump(exclude_none=True)
