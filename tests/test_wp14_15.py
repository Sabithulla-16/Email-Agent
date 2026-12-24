"""WP-14, WP-15, and Section 5 carry-over tests."""

import re
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest
from httpx import ASGITransport, AsyncClient

from app.api.v1.account import delete_user_account_data
from app.core.config import Settings
from app.core.errors import ValidationError
from app.main import create_app
from app.models.db import EmailListItem, UserRow
from app.services.auth_service import INITIAL_SCOPES, AuthService
from app.services.gmail_client import GmailClient
from app.services.groq_service import GroqService
from app.services.inbox_qa import InboxQAService

ROOT = Path(__file__).resolve().parent.parent


def test_no_select_star_anywhere_in_app() -> None:
    """Verify no select('*') remains anywhere in app/."""
    pattern = re.compile(r'\.select\(\s*["\']\*["\']\s*\)')
    for py_file in (ROOT / "app").rglob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        assert not pattern.search(text), f"Found select('*') in {py_file.relative_to(ROOT)}"


def test_groq_service_wires_max_retries_from_settings() -> None:
    """LOW-11: GroqService passes GROQ_MAX_RETRIES to AsyncGroq."""
    settings = Settings(ENVIRONMENT="test", GROQ_MAX_RETRIES=4)
    svc = GroqService(settings=settings)
    assert svc.client.max_retries == 4
    user_cli = svc.get_client("gsk_user_key")
    assert user_cli.max_retries == 4


def test_gmail_client_enables_discovery_cache() -> None:
    """LOW-14: GmailClient builds discovery service with cache_discovery=True."""
    client = GmailClient(access_token="tok")
    with patch("app.services.gmail_client.build") as mock_build:
        client._get_service()
        assert mock_build.call_args.kwargs["cache_discovery"] is True


@pytest.mark.asyncio
async def test_rule_trust_level_rejects_invalid_value_with_422() -> None:
    """LOW-16: Invalid trust_level returns field-level 422."""
    from app.api.deps import get_current_user, get_rule_repo, verify_csrf

    now = datetime.now(UTC)
    caller = UserRow(
        id=uuid4(),
        google_sub="sub-r",
        email="r@example.com",
        created_at=now,
        updated_at=now,
    )
    app = create_app(Settings(ENVIRONMENT="test"))
    app.dependency_overrides[get_current_user] = lambda: caller
    app.dependency_overrides[get_rule_repo] = lambda: MagicMock()
    app.dependency_overrides[verify_csrf] = lambda: None

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
            res = await ac.post(
                "/api/v1/features/rules",
                json={
                    "condition": {"sender": "a@b.com"},
                    "action": {"label": "VIP"},
                    "trust_level": "invalid_level",
                },
            )
        assert res.status_code == 422
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_auth_exchange_hides_provider_error_body_from_client() -> None:
    """LOW-17: Provider error bodies are logged server-side, not returned to client."""
    svc = AuthService(user_repo=MagicMock(), settings=Settings(ENVIRONMENT="test"))
    mock_resp = httpx.Response(400, text="internal-provider-secret-error-detail")
    with patch("app.services.auth_service.httpx.AsyncClient") as mock_cli_cls:
        mock_cli_cls.return_value.__aenter__.return_value.post = AsyncMock(return_value=mock_resp)
        with pytest.raises(ValidationError) as exc_info:
            await svc.exchange_code_for_tokens("code", "verifier")
    assert "internal-provider-secret-error-detail" not in exc_info.value.message


@pytest.mark.asyncio
async def test_inbox_qa_uses_bulk_analysis_lookup() -> None:
    """LOW-7 (perf): InboxQAService calls get_analyses_by_email_ids once instead of N queries."""
    uid = uuid4()
    now = datetime.now(UTC)
    emails = [
        EmailListItem(
            id=uuid4(),
            user_id=uid,
            gmail_msg_id=f"gm-{i}",
            thread_id=f"thr-{i}",
            sender="Alice",
            sender_email="alice@example.com",
            subject=f"Sub {i}",
            received_at=now,
            has_attachments=False,
            labels=["INBOX"],
        )
        for i in range(5)
    ]
    email_repo = MagicMock()
    email_repo.list_by_user = AsyncMock(return_value=emails)
    email_repo.get_analyses_by_email_ids = AsyncMock(return_value={})
    email_repo.get_analysis = AsyncMock()

    qa = InboxQAService(email_repo=email_repo, settings=Settings(ENVIRONMENT="test"))
    mock_groq_client = MagicMock()
    mock_groq_client.chat.completions.create = AsyncMock(
        return_value=SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content="All good"))]
        )
    )
    qa.groq_service = MagicMock()
    qa.groq_service.get_client.return_value = mock_groq_client
    await qa.answer_question(uid, "what happened?")

    email_repo.get_analyses_by_email_ids.assert_awaited_once()
    email_repo.get_analysis.assert_not_awaited()


@pytest.mark.asyncio
async def test_account_deletion_sets_tombstone_first_and_purges_redis() -> None:
    """Section 5.1: Deletion tombstones users row first and purges Redis keys."""
    uid = uuid4()
    ops: list[tuple[str, str]] = []

    class FakeTable:
        def __init__(self, name: str) -> None:
            self.name = name
            self._op = ""

        def update(self, _payload: dict[str, object]) -> "FakeTable":
            self._op = "update"
            return self

        def delete(self) -> "FakeTable":
            self._op = "delete"
            return self

        def insert(self, _payload: dict[str, object]) -> "FakeTable":
            self._op = "insert"
            return self

        def eq(self, *_a: object) -> "FakeTable":
            return self

        async def execute(self) -> SimpleNamespace:
            ops.append((self.name, self._op))
            return SimpleNamespace(data=[])

    fake_client = MagicMock()
    fake_client.table.side_effect = FakeTable

    user_repo = MagicMock()
    user_repo.client = fake_client
    user_repo.get_oauth_token = AsyncMock(return_value=None)
    auth_svc = MagicMock()

    fake_redis = MagicMock()
    fake_redis.delete = AsyncMock()

    with patch("app.queue.redis.get_redis", return_value=fake_redis):
        res = await delete_user_account_data(uid, user_repo, auth_svc)

    assert res["status"] == "deleted"
    assert ops[0] == ("users", "update")
    assert fake_redis.delete.await_count >= 2


def test_narrow_gmail_scopes_and_docs_consistency() -> None:
    """Section 5.2 & WP-14: narrow scopes, LICENSE present, .env.example & README match."""
    assert "https://www.googleapis.com/auth/gmail.readonly" not in INITIAL_SCOPES
    assert "https://www.googleapis.com/auth/gmail.modify" in INITIAL_SCOPES
    assert (ROOT / "LICENSE").exists()

    env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
    defaults = Settings()
    assert defaults.GROQ_FAST_MODEL in env_example
    assert defaults.GROQ_DRAFT_MODEL in env_example

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "27 tables enforce RLS" in readme
    assert "CRON_SECRET" in readme


def test_all_literal_select_columns_in_app_match_migrations() -> None:
    """Every literal .select('col1,col2,...') in app/ must match migration schema."""
    import ast

    from tests.schema_validator import load_migration_schema

    schema = load_migration_schema()
    for py_file in (ROOT / "app").rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "select"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                cur = node.func.value
                tbl = None
                while isinstance(cur, ast.Call) and isinstance(cur.func, ast.Attribute):
                    if (
                        cur.func.attr == "table"
                        and cur.args
                        and isinstance(cur.args[0], ast.Constant)
                    ):
                        tbl = str(cur.args[0].value).lower()
                        break
                    cur = cur.func.value
                if tbl and tbl in schema:
                    cols = [c.strip().lower() for c in node.args[0].value.split(",") if c.strip()]
                    for col in cols:
                        assert col in schema[tbl], (
                            f"Unknown column '{col}' on table '{tbl}' in "
                            f"{py_file.relative_to(ROOT)}:{node.lineno}"
                        )
