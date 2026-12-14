"""WP-8 & WP-9 tests: supply-chain lockfile/CI checks and SSRF safe_fetch / unsubscribe audit."""

import ast
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import httpx
import pytest

from app.core.safe_fetch import is_safe_public_url, safe_fetch
from app.models.db import EmailRow
from app.services.unsubscribe_service import UnsubscribeService

ROOT = Path(__file__).resolve().parent.parent


def test_ci_and_dockerfiles_pin_uv_and_use_frozen_lockfile() -> None:
    """CI, security-audit, Dockerfiles, and Render blueprints pin uv and use frozen uv.lock."""
    ci_text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "uv lock --check" in ci_text
    assert "uv sync --frozen" in ci_text
    assert "pip-audit" in ci_text

    sec_text = (ROOT / ".github" / "workflows" / "security-audit.yml").read_text(encoding="utf-8")
    assert "schedule:" in sec_text
    assert "pip-audit" in sec_text

    for df in ("Dockerfile.api", "Dockerfile.worker"):
        text = (ROOT / df).read_text(encoding="utf-8")
        assert "0.6.16" in text
        assert "uv sync --frozen" in text

    for bp in ("render.yaml", "render.staging.yaml"):
        text = (ROOT / bp).read_text(encoding="utf-8")
        assert "uv==0.6.16" in text


def test_no_unapproved_outbound_http_clients_in_app() -> None:
    """Only approved modules may import httpx/requests/aiohttp (extra_extractors is static)."""
    allowed_httpx = {
        "app/core/safe_fetch.py",
        "app/services/unsubscribe_service.py",
        "app/services/auth_service.py",
        "app/services/telegram_client.py",
        "app/api/v1/account.py",
    }
    for py_file in (ROOT / "app").rglob("*.py"):
        rel = py_file.relative_to(ROOT).as_posix()
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in ("httpx", "requests", "aiohttp"):
                        assert rel in allowed_httpx, f"Unexpected HTTP client {alias.name} in {rel}"
            elif isinstance(node, ast.ImportFrom) and node.module in (
                "httpx",
                "requests",
                "aiohttp",
            ):
                assert rel in allowed_httpx, f"Unexpected HTTP client {node.module} in {rel}"


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://example.com/unsub",
        "file:///etc/passwd",
        "https://169.254.169.254/latest/meta-data/",
        "https://metadata.google.internal/computeMetadata/v1/",
        "https://localhost/admin",
        "https://127.0.0.1/unsub",
        "https://10.0.0.1/internal",
        "https://192.168.1.1/router",
        "https://[::ffff:127.0.0.1]/loopback",
    ],
)
@pytest.mark.asyncio
async def test_safe_fetch_blocks_ssrf_targets(bad_url: str) -> None:
    """safe_fetch rejects metadata IPs, localhost, private IPs, and non-HTTPS schemes."""
    assert is_safe_public_url(bad_url) is False
    with patch("app.core.safe_fetch.logger") as mock_logger:
        res = await safe_fetch(bad_url)
    assert res is None
    mock_logger.warning.assert_called()


@pytest.mark.asyncio
async def test_safe_fetch_blocks_redirect_chain_to_loopback() -> None:
    """A public HTTPS URL redirecting to 127.0.0.1 is blocked before following the hop."""
    with patch(
        "app.core.safe_fetch.socket.getaddrinfo",
        side_effect=lambda host, _port: (
            [(2, 1, 6, "", ("93.184.216.34", 0))]
            if host == "public.example.com"
            else [(2, 1, 6, "", ("127.0.0.1", 0))]
        ),
    ):
        mock_client = MagicMock()
        mock_client.get = AsyncMock(
            return_value=httpx.Response(
                302,
                headers={"location": "https://127.0.0.1/steal"},
            )
        )
        res = await safe_fetch("https://public.example.com/start", client=mock_client)
        assert res is None
        assert mock_client.get.await_count == 1


@pytest.mark.asyncio
async def test_unsubscribe_rejects_ssrf_url_and_redirect() -> None:
    """UnsubscribeService blocks metadata/private URLs without raising to the user."""
    uid = uuid4()
    now = datetime.now(UTC)
    email = EmailRow(
        id=uuid4(),
        user_id=uid,
        gmail_msg_id="m-ssrf",
        thread_id="t-ssrf",
        sender="Evil",
        sender_email="evil@example.com",
        subject="Unsub",
        received_at=now,
        body_clean="body",
        list_unsubscribe="<https://169.254.169.254/latest/meta-data/>",
        labels=["INBOX"],
        created_at=now,
        updated_at=now,
    )
    email_repo = MagicMock()
    email_repo.get_by_id = AsyncMock(return_value=email)
    email_repo.list_newsletters_by_user = AsyncMock(return_value=[])
    auth_service = MagicMock()
    auth_service.get_valid_access_token = AsyncMock(return_value="tok")

    svc = UnsubscribeService(email_repo=email_repo, auth_service=auth_service)
    res = await svc.unsubscribe_and_archive(uid, email.id)
    assert res["unsubscribed"] is False
