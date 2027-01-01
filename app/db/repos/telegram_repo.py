"""Telegram bot link, token, callback, and interaction state repository."""

from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from app.core.errors import ConflictError
from app.db.repos.base import BaseRepo
from app.models.db import (
    CallbackTokenRow,
    PendingInteractionRow,
    TelegramLinkRow,
    TelegramLinkTokenRow,
)


class TelegramRepo(BaseRepo):
    """Encapsulates Telegram bot integration tables and single-use token consumption."""

    # -------------------------------------------------------------------------
    # Telegram Links
    # -------------------------------------------------------------------------
    async def get_link_by_chat_id(self, chat_id: int) -> TelegramLinkRow | None:
        async def _query() -> list[dict[str, Any]]:
            res = await (
                self.client.table("telegram_links")
                .select("user_id,chat_id,is_active,linked_at,updated_at")
                .eq("chat_id", chat_id)
                .eq("is_active", True)
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        if not data:
            return None
        return TelegramLinkRow.model_validate(data[0])

    async def get_link_by_user_id(self, user_id: UUID | str) -> TelegramLinkRow | None:
        async def _query() -> list[dict[str, Any]]:
            res = await (
                self.client.table("telegram_links")
                .select("user_id,chat_id,is_active,linked_at,updated_at")
                .eq("user_id", str(user_id))
                .eq("is_active", True)
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        if not data:
            return None
        return TelegramLinkRow.model_validate(data[0])

    async def link_chat(self, user_id: UUID | str, chat_id: int) -> TelegramLinkRow:
        existing = await self.get_link_by_chat_id(chat_id)
        if existing and existing.is_active and str(existing.user_id) != str(user_id):
            raise ConflictError(
                "This Telegram chat is already linked to another account. Disconnect it first."
            )

        payload = {
            "user_id": str(user_id),
            "chat_id": chat_id,
            "is_active": True,
            "linked_at": datetime.now(UTC).isoformat(),
        }

        async def _query() -> list[dict[str, Any]]:
            res = await (
                self.client.table("telegram_links").upsert(payload, on_conflict="chat_id").execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return TelegramLinkRow.model_validate(data[0])

    async def deactivate_chat(self, chat_id: int, user_id: UUID | str | None = None) -> None:
        """Called when bot is blocked (HTTP 403) or user runs /disconnect."""

        async def _query() -> None:
            q = (
                self.client.table("telegram_links")
                .update({"is_active": False})
                .eq("chat_id", chat_id)
            )
            if user_id is not None:
                q = q.eq("user_id", str(user_id))
            await q.execute()

        await self._execute_with_retry(_query)

    # -------------------------------------------------------------------------
    # Single-use Deep Link Tokens
    # -------------------------------------------------------------------------
    async def create_link_token(
        self, token_hash: str, user_id: UUID | str, expires_at: datetime
    ) -> TelegramLinkTokenRow:
        payload = {
            "token_hash": token_hash,
            "user_id": str(user_id),
            "expires_at": expires_at.isoformat(),
        }

        async def _query() -> list[dict[str, Any]]:
            res = await self.client.table("telegram_link_tokens").insert(payload).execute()
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return TelegramLinkTokenRow.model_validate(data[0])

    async def consume_link_token(self, token_hash: str) -> UUID | None:
        """Atomic compare-and-set: set used_at WHERE used_at IS NULL AND expires_at > now().

        Succeeds only if exactly one row was updated. Returns user_id if valid.
        """
        now_iso = datetime.now(UTC).isoformat()

        async def _query() -> list[dict[str, Any]]:
            res = await (
                self.client.table("telegram_link_tokens")
                .update({"used_at": now_iso})
                .eq("token_hash", token_hash)
                .is_("used_at", "null")
                .gt("expires_at", now_iso)
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        if len(data) != 1:
            return None
        return UUID(data[0]["user_id"])

    # -------------------------------------------------------------------------
    # Single-use Inline Button Callback Tokens
    # -------------------------------------------------------------------------
    async def create_callback_token(
        self,
        token: str,
        user_id: UUID | str,
        chat_id: int,
        draft_id: UUID | str,
        action: str,
        expires_at: datetime,
    ) -> CallbackTokenRow:
        payload = {
            "token": token,
            "user_id": str(user_id),
            "chat_id": chat_id,
            "draft_id": str(draft_id),
            "action": action,
            "expires_at": expires_at.isoformat(),
        }

        async def _query() -> list[dict[str, Any]]:
            res = await self.client.table("callback_tokens").insert(payload).execute()
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return CallbackTokenRow.model_validate(data[0])

    async def consume_callback_token(self, token: str, chat_id: int) -> CallbackTokenRow | None:
        """Atomic single-use token consumption.

        Matches token + chat_id, ensures used_at IS NULL and expires_at > now().
        """
        now_iso = datetime.now(UTC).isoformat()

        async def _query() -> list[dict[str, Any]]:
            res = await (
                self.client.table("callback_tokens")
                .update({"used_at": now_iso})
                .eq("token", token)
                .eq("chat_id", chat_id)
                .is_("used_at", "null")
                .gt("expires_at", now_iso)
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        if len(data) != 1:
            return None
        return CallbackTokenRow.model_validate(data[0])

    # -------------------------------------------------------------------------
    # Pending Interactions (ForceReply state)
    # -------------------------------------------------------------------------
    async def set_pending_interaction(
        self,
        chat_id: int,
        user_id: UUID | str,
        draft_id: UUID | str,
        interaction_type: str,
        expires_at: datetime,
    ) -> PendingInteractionRow:
        payload = {
            "chat_id": chat_id,
            "user_id": str(user_id),
            "draft_id": str(draft_id),
            "type": interaction_type,
            "expires_at": expires_at.isoformat(),
        }

        async def _query() -> list[dict[str, Any]]:
            res = await (
                self.client.table("pending_interactions")
                .upsert(payload, on_conflict="chat_id")
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return PendingInteractionRow.model_validate(data[0])

    async def get_and_clear_pending_interaction(self, chat_id: int) -> PendingInteractionRow | None:
        now_iso = datetime.now(UTC).isoformat()

        async def _query_select() -> list[dict[str, Any]]:
            res = await (
                self.client.table("pending_interactions")
                .select("chat_id,user_id,draft_id,type,expires_at,created_at")
                .eq("chat_id", chat_id)
                .gt("expires_at", now_iso)
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query_select)
        if not data:
            return None

        # Delete immediately so it cannot be reused
        async def _query_delete() -> None:
            await (
                self.client.table("pending_interactions").delete().eq("chat_id", chat_id).execute()
            )

        await self._execute_with_retry(_query_delete)
        return PendingInteractionRow.model_validate(data[0])

    # -------------------------------------------------------------------------
    # Webhook Update State & Dead-Letter Tracking
    # -------------------------------------------------------------------------
    async def claim_update(self, update_id: int, lease_seconds: int = 120) -> str:
        """Atomically claim a Telegram update_id for processing.

        Returns 'acquired', 'already_completed', or 'in_progress'.
        """

        async def _rpc() -> Any:
            res = await self.client.rpc(
                "claim_telegram_update",
                {"p_update_id": update_id, "p_lease_seconds": lease_seconds},
            ).execute()
            return res.data

        data = await self._execute_with_retry(_rpc)
        if isinstance(data, str) and data in ("acquired", "already_completed", "in_progress"):
            return data
        return "acquired"

    async def mark_update_completed(self, update_id: int) -> None:
        """Mark a Telegram update_id as successfully completed."""
        now_iso = datetime.now(UTC).isoformat()

        async def _query() -> None:
            await (
                self.client.table("telegram_updates")
                .update(
                    {
                        "status": "completed",
                        "completed_at": now_iso,
                        "locked_until": None,
                        "updated_at": now_iso,
                    }
                )
                .eq("update_id", update_id)
                .execute()
            )

        await self._execute_with_retry(_query)

    async def mark_update_failed(
        self, update_id: int, error: str, *, permanent: bool = False
    ) -> None:
        """Mark a Telegram update_id as failed (releasing its processing lease)."""
        now_iso = datetime.now(UTC).isoformat()
        err_msg = f"[permanent] {error}" if permanent else error

        async def _query() -> None:
            await (
                self.client.table("telegram_updates")
                .update(
                    {
                        "status": "failed",
                        "last_error": err_msg[:500],
                        "locked_until": None,
                        "updated_at": now_iso,
                    }
                )
                .eq("update_id", update_id)
                .execute()
            )

        await self._execute_with_retry(_query)

    async def record_dead_letter(
        self,
        update_id: int,
        payload: dict[str, Any],
        error_type: str,
        error_detail: str,
        attempt_count: int = 1,
    ) -> None:
        """Persist a permanently failed or retry-exhausted Telegram update (redacting secrets)."""
        import copy
        import re

        safe_payload = copy.deepcopy(payload)
        msg = safe_payload.get("message")
        if isinstance(msg, dict) and isinstance(msg.get("text"), str):
            text_val = msg["text"]
            if text_val.strip().lower().startswith("/setkey"):
                msg["text"] = "/setkey [REDACTED]"
            else:
                msg["text"] = re.sub(r"gsk_[A-Za-z0-9_-]+", "[REDACTED]", text_val)

        safe_error = re.sub(r"gsk_[A-Za-z0-9_-]+", "[REDACTED]", error_detail)[:1000]
        row = {
            "update_id": update_id,
            "payload_json": safe_payload,
            "error_type": error_type[:100],
            "error_detail": safe_error,
            "attempt_count": attempt_count,
        }

        async def _query() -> None:
            await self.client.table("telegram_dead_letters").insert(row).execute()

        await self._execute_with_retry(_query)
