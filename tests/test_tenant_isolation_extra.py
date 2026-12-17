"""Unit tests verifying tenant-scoped parameters in DraftRepo and TelegramRepo."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.db.repos.draft_repo import DraftRepo
from app.db.repos.telegram_repo import TelegramRepo


@pytest.mark.asyncio
async def test_draft_repo_passes_user_id_to_rpcs_and_queries() -> None:
    uid = uuid4()
    did = uuid4()
    eid = uuid4()

    client = MagicMock()
    rpc_exec = MagicMock()
    rpc_exec.execute = AsyncMock(
        return_value=MagicMock(
            data={
                "id": str(did),
                "user_id": str(uid),
                "email_id": str(eid),
                "status": "approved",
                "current_version": 1,
                "idempotency_key": "draft_abc",
                "expires_at": "2026-12-20T00:00:00+00:00",
                "created_at": "2026-12-17T00:00:00+00:00",
                "updated_at": "2026-12-17T00:00:00+00:00",
            }
        )
    )
    client.rpc.return_value = rpc_exec

    repo = DraftRepo(client)
    await repo.transition_draft(did, "pending_approval", "approved", user_id=uid)
    rpc_params = client.rpc.call_args.args[1]
    assert rpc_params["p_user_id"] == str(uid)


@pytest.mark.asyncio
async def test_telegram_repo_deactivate_chat_scopes_by_user_id() -> None:
    uid = uuid4()
    builder = MagicMock()
    builder.update.return_value = builder
    builder.eq.return_value = builder
    builder.execute = AsyncMock(return_value=MagicMock(data=[]))

    client = MagicMock()
    client.table.return_value = builder

    repo = TelegramRepo(client)
    await repo.deactivate_chat(12345, user_id=uid)
    eq_calls = [c.args for c in builder.eq.call_args_list]
    assert ("chat_id", 12345) in eq_calls
    assert ("user_id", str(uid)) in eq_calls
