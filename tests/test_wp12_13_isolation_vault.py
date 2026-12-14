"""WP-12 & WP-13 tests: query-level tenant isolation and fail-closed / rotation-safe vault."""

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.vault import TokenVault, TokenVaultError
from app.db.repos.draft_repo import DraftRepo
from app.db.repos.email_repo import EmailRepo

ROOT = Path(__file__).resolve().parent.parent


def test_no_unscoped_repo_calls_in_app() -> None:
    """Fail if any module in app/ calls an _unscoped_* repository helper."""
    for py_file in (ROOT / "app").rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr.startswith("_unscoped_"):
                raise AssertionError(
                    f"Forbidden call to {node.attr} in {py_file.relative_to(ROOT)}"
                )


def _make_scoped_fake_client(rows: list[dict[str, object]]) -> MagicMock:
    class ScopedQuery:
        def __init__(self) -> None:
            self._filters: list[tuple[str, object]] = []

        def select(self, *_a: object) -> "ScopedQuery":
            return self

        def eq(self, col: str, val: object) -> "ScopedQuery":
            self._filters.append((col, val))
            return self

        async def execute(self) -> SimpleNamespace:
            matched = [r for r in rows if all(str(r.get(k)) == str(v) for k, v in self._filters)]
            return SimpleNamespace(data=matched)

    client = MagicMock()
    client.table.side_effect = lambda _name: ScopedQuery()
    return client


@pytest.mark.asyncio
async def test_email_repo_cross_tenant_isolation_in_query() -> None:
    """EmailRepo.get_by_id pushes user_id into query and returns None for another tenant."""
    owner_id = uuid4()
    other_id = uuid4()
    email_id = uuid4()
    now = datetime.now(UTC)

    client = _make_scoped_fake_client(
        [
            {
                "id": str(email_id),
                "user_id": str(owner_id),
                "gmail_msg_id": "gm-1",
                "thread_id": "thr-1",
                "sender": "Alice",
                "sender_email": "alice@example.com",
                "subject": "Hi",
                "received_at": now.isoformat(),
                "body_clean": "Hello",
                "has_attachments": False,
                "labels": ["INBOX"],
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            }
        ]
    )
    vault = TokenVault(
        Settings(TOKEN_ENCRYPTION_KEY="test-aes-key-32-characters-exact", TOKEN_KEY_VERSION=1)
    )
    repo = EmailRepo(client=client, vault=vault)

    assert await repo.get_by_id(email_id, other_id) is None
    own = await repo.get_by_id(email_id, owner_id)
    assert own is not None
    assert own.id == email_id


@pytest.mark.asyncio
async def test_draft_repo_cross_tenant_isolation_in_query() -> None:
    """DraftRepo.get_by_id pushes user_id into query and returns None for another tenant."""
    owner_id = uuid4()
    other_id = uuid4()
    draft_id = uuid4()
    email_id = uuid4()
    now = datetime.now(UTC)

    client = _make_scoped_fake_client(
        [
            {
                "id": str(draft_id),
                "user_id": str(owner_id),
                "email_id": str(email_id),
                "status": "pending_approval",
                "current_version": 1,
                "idempotency_key": "idem-x",
                "expires_at": (now + timedelta(hours=1)).isoformat(),
                "created_at": now.isoformat(),
                "updated_at": now.isoformat(),
            }
        ]
    )
    repo = DraftRepo(client=client)

    assert await repo.get_by_id(draft_id, other_id) is None
    own = await repo.get_by_id(draft_id, owner_id)
    assert own is not None
    assert own.id == draft_id


@pytest.mark.parametrize(
    "malformed",
    [
        "enc:v1",
        "enc:vabc:AAAA",
        "enc:v1:",
        "enc:v1:not-valid-base64!!!",
    ],
)
def test_vault_decrypt_field_fails_closed_on_malformed_input(malformed: str) -> None:
    """Any enc:v* prefixed value with malformed structure/version must raise TokenVaultError."""
    vault = TokenVault(
        Settings(TOKEN_ENCRYPTION_KEY="test-aes-key-32-characters-exact", TOKEN_KEY_VERSION=1)
    )
    with pytest.raises(TokenVaultError):
        vault.decrypt_field(malformed)

    # Legacy unprefixed plaintext still passes through
    assert vault.decrypt_field("legacy plaintext") == "legacy plaintext"


def test_vault_blind_index_survives_key_rotation() -> None:
    """Blind index lookup succeeds after rotating encryption key via candidates or index key."""
    key_v1 = "11111111111111111111111111111111"
    key_v2 = "22222222222222222222222222222222"

    vault_v1 = TokenVault(Settings(TOKEN_ENCRYPTION_KEY=key_v1, TOKEN_KEY_VERSION=1))
    old_idx = vault_v1.blind_index("alice@example.com")

    vault_v2 = TokenVault(
        Settings(
            TOKEN_ENCRYPTION_KEY=key_v2,
            TOKEN_KEY_VERSION=2,
            TOKEN_SECONDARY_KEYS={1: SecretStr(key_v1)},
        )
    )
    candidates = vault_v2.blind_index_candidates("Alice@Example.com")
    assert old_idx in candidates
    assert vault_v2.blind_index("alice@example.com") in candidates

    # Dedicated TOKEN_INDEX_KEY stays identical across encryption key rotations
    idx_key = SecretStr("33333333333333333333333333333333")
    v_rot1 = TokenVault(
        Settings(TOKEN_ENCRYPTION_KEY=key_v1, TOKEN_KEY_VERSION=1, TOKEN_INDEX_KEY=idx_key)
    )
    v_rot2 = TokenVault(
        Settings(TOKEN_ENCRYPTION_KEY=key_v2, TOKEN_KEY_VERSION=2, TOKEN_INDEX_KEY=idx_key)
    )
    assert v_rot1.blind_index("alice@example.com") == v_rot2.blind_index("alice@example.com")
