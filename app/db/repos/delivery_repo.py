"""Repository for persistent outbound Gmail delivery operations and attempt history."""

from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from app.db.repos.base import BaseRepo
from app.models.db import DeliveryAttemptRow, DeliveryOperationRow, DeliveryStatus

_OP_COLS = (
    "id,operation_id,user_id,draft_id,scheduled_email_id,idempotency_key,"
    "mime_payload_hash,recipient,subject,thread_id,status,sent_gmail_msg_id,"
    "failure_reason,attempt_count,last_attempt_at,created_at,updated_at"
)
_ATTEMPT_COLS = (
    "id,delivery_operation_id,user_id,attempt_number,outcome,"
    "gmail_msg_id,error_code,error_detail,duration_ms,created_at"
)


class DeliveryRepo(BaseRepo):
    """Encapsulates tenant-scoped CRUD for delivery_operations and delivery_attempts."""

    async def create_operation(
        self,
        *,
        operation_id: str,
        user_id: UUID | str,
        draft_id: UUID | str | None = None,
        scheduled_email_id: UUID | str | None = None,
        idempotency_key: str,
        mime_payload_hash: str,
        recipient: str,
        subject: str = "",
        thread_id: str | None = None,
        status: DeliveryStatus = DeliveryStatus.SENDING,
        attempt_count: int = 1,
    ) -> DeliveryOperationRow:
        now = datetime.now(UTC).isoformat()
        payload: dict[str, Any] = {
            "operation_id": operation_id,
            "user_id": str(user_id),
            "idempotency_key": idempotency_key,
            "mime_payload_hash": mime_payload_hash,
            "recipient": recipient,
            "subject": subject,
            "thread_id": thread_id,
            "status": status.value,
            "attempt_count": attempt_count,
            "last_attempt_at": now,
        }
        if draft_id is not None:
            payload["draft_id"] = str(draft_id)
        if scheduled_email_id is not None:
            payload["scheduled_email_id"] = str(scheduled_email_id)

        async def _query() -> list[dict[str, Any]]:
            res = await self.client.table("delivery_operations").insert(payload).execute()
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return DeliveryOperationRow.model_validate(data[0])

    async def get_latest_by_draft_id(
        self, draft_id: UUID | str, user_id: UUID | str
    ) -> DeliveryOperationRow | None:
        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("delivery_operations")
                .select(_OP_COLS)
                .eq("draft_id", str(draft_id))
                .eq("user_id", str(user_id))
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        if not data:
            return None
        return DeliveryOperationRow.model_validate(data[0])

    async def update_operation_status(
        self,
        operation_id: str,
        user_id: UUID | str,
        *,
        status: DeliveryStatus,
        sent_gmail_msg_id: str | None = None,
        failure_reason: str | None = None,
        attempt_count: int | None = None,
    ) -> DeliveryOperationRow | None:
        update_payload: dict[str, Any] = {
            "status": status.value,
            "last_attempt_at": datetime.now(UTC).isoformat(),
        }
        if sent_gmail_msg_id is not None:
            update_payload["sent_gmail_msg_id"] = sent_gmail_msg_id
        if failure_reason is not None:
            update_payload["failure_reason"] = failure_reason
        if attempt_count is not None:
            update_payload["attempt_count"] = attempt_count

        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("delivery_operations")
                .update(update_payload)
                .eq("operation_id", operation_id)
                .eq("user_id", str(user_id))
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        if not data:
            return None
        return DeliveryOperationRow.model_validate(data[0])

    async def record_attempt(
        self,
        *,
        delivery_operation_id: UUID | str,
        user_id: UUID | str,
        attempt_number: int,
        outcome: str,
        gmail_msg_id: str | None = None,
        error_code: str | None = None,
        error_detail: str | None = None,
        duration_ms: int | None = None,
    ) -> DeliveryAttemptRow:
        payload: dict[str, Any] = {
            "delivery_operation_id": str(delivery_operation_id),
            "user_id": str(user_id),
            "attempt_number": attempt_number,
            "outcome": outcome,
        }
        if gmail_msg_id is not None:
            payload["gmail_msg_id"] = gmail_msg_id
        if error_code is not None:
            payload["error_code"] = error_code
        if error_detail is not None:
            payload["error_detail"] = error_detail[:500]
        if duration_ms is not None:
            payload["duration_ms"] = duration_ms

        async def _query() -> list[dict[str, Any]]:
            res = await self.client.table("delivery_attempts").insert(payload).execute()
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return DeliveryAttemptRow.model_validate(data[0])

    async def list_attempts(
        self, delivery_operation_id: UUID | str, user_id: UUID | str
    ) -> list[DeliveryAttemptRow]:
        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("delivery_attempts")
                .select(_ATTEMPT_COLS)
                .eq("delivery_operation_id", str(delivery_operation_id))
                .eq("user_id", str(user_id))
                .order("attempt_number", desc=False)
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return [DeliveryAttemptRow.model_validate(r) for r in data]

    async def list_stale_or_ambiguous(
        self, *, user_id: UUID | str | None = None, limit: int = 50
    ) -> list[DeliveryOperationRow]:
        async def _query() -> list[dict[str, Any]]:
            q = (
                self.client.table("delivery_operations")
                .select(_OP_COLS)
                .in_("status", ["sending", "unknown", "reconciliation_required"])
            )
            if user_id is not None:
                q = q.eq("user_id", str(user_id))
            res = await q.order("updated_at", desc=False).limit(limit).execute()
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return [DeliveryOperationRow.model_validate(r) for r in data]
