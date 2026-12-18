"""Repository for tenant-scoped Google Calendar events and reminder state tracking."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast
from uuid import UUID

from app.db.repos.base import BaseRepo
from app.models.db import (
    CalendarEventRow,
    CalendarEventStatus,
    CalendarReminderRow,
    CalendarReminderStatus,
    CalendarReminderType,
)

_EVENT_COLS = (
    "id,user_id,email_id,google_event_id,html_link,title,start_at,end_at,"
    "timezone,location,description,participants,conflict_summary,status,created_at,updated_at"
)
_REMINDER_COLS = (
    "id,user_id,calendar_event_id,google_event_id,event_title,event_start_at,"
    "event_end_at,event_location,html_link,related_email_id,reminder_type,"
    "scheduled_for,status,attempt_count,last_failure,sent_at,telegram_message_id,"
    "created_at,updated_at"
)


class CalendarRepo(BaseRepo):
    """Encapsulates tenant-scoped CRUD for calendar_events and calendar_reminders."""

    async def create_event_record(
        self,
        *,
        user_id: UUID | str,
        title: str,
        start_at: datetime,
        end_at: datetime,
        timezone_str: str = "Asia/Kolkata",
        location: str = "",
        description: str = "",
        participants: list[str] | None = None,
        conflict_summary: str | None = None,
        email_id: UUID | str | None = None,
        status: CalendarEventStatus = CalendarEventStatus.PENDING_APPROVAL,
        google_event_id: str | None = None,
        html_link: str | None = None,
    ) -> CalendarEventRow:
        payload: dict[str, Any] = {
            "user_id": str(user_id),
            "title": title,
            "start_at": start_at.isoformat(),
            "end_at": end_at.isoformat(),
            "timezone": timezone_str,
            "location": location,
            "description": description,
            "participants": participants or [],
            "conflict_summary": conflict_summary,
            "status": status.value,
        }
        if email_id is not None:
            payload["email_id"] = str(email_id)
        if google_event_id is not None:
            payload["google_event_id"] = google_event_id
        if html_link is not None:
            payload["html_link"] = html_link

        async def _query() -> list[dict[str, Any]]:
            res = await self.client.table("calendar_events").insert(payload).execute()
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return CalendarEventRow.model_validate(data[0])

    async def get_event_by_id(
        self, event_id: UUID | str, user_id: UUID | str
    ) -> CalendarEventRow | None:
        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("calendar_events")
                .select(_EVENT_COLS)
                .eq("id", str(event_id))
                .eq("user_id", str(user_id))
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return CalendarEventRow.model_validate(data[0]) if data else None

    async def get_event_by_email_id(
        self, email_id: UUID | str, user_id: UUID | str
    ) -> CalendarEventRow | None:
        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("calendar_events")
                .select(_EVENT_COLS)
                .eq("email_id", str(email_id))
                .eq("user_id", str(user_id))
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return CalendarEventRow.model_validate(data[0]) if data else None

    async def update_event_record(
        self, event_id: UUID | str, user_id: UUID | str, updates: dict[str, Any]
    ) -> CalendarEventRow | None:
        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("calendar_events")
                .update(updates)
                .eq("id", str(event_id))
                .eq("user_id", str(user_id))
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return CalendarEventRow.model_validate(data[0]) if data else None

    async def upsert_reminder(
        self,
        *,
        user_id: UUID | str,
        google_event_id: str,
        event_title: str,
        event_start_at: datetime,
        event_end_at: datetime,
        reminder_type: CalendarReminderType,
        scheduled_for: datetime,
        event_location: str = "",
        html_link: str | None = None,
        calendar_event_id: UUID | str | None = None,
        related_email_id: UUID | str | None = None,
    ) -> CalendarReminderRow | None:
        """Create a pending reminder idempotently (deduplicated on user+event+type+start)."""
        payload: dict[str, Any] = {
            "user_id": str(user_id),
            "google_event_id": google_event_id,
            "event_title": event_title,
            "event_start_at": event_start_at.isoformat(),
            "event_end_at": event_end_at.isoformat(),
            "event_location": event_location,
            "html_link": html_link,
            "reminder_type": reminder_type.value,
            "scheduled_for": scheduled_for.isoformat(),
            "status": CalendarReminderStatus.PENDING.value,
        }
        if calendar_event_id is not None:
            payload["calendar_event_id"] = str(calendar_event_id)
        if related_email_id is not None:
            payload["related_email_id"] = str(related_email_id)

        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("calendar_reminders")
                .upsert(
                    payload,
                    on_conflict="user_id,google_event_id,reminder_type,event_start_at",
                    ignore_duplicates=True,
                )
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        if data:
            return CalendarReminderRow.model_validate(data[0])
        return None

    async def list_due_reminders(self, now: datetime, limit: int = 50) -> list[CalendarReminderRow]:
        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("calendar_reminders")
                .select(_REMINDER_COLS)
                .in_("status", ["pending", "failed"])
                .lte("scheduled_for", now.isoformat())
                .lt("attempt_count", 3)
                .order("scheduled_for", desc=False)
                .limit(limit)
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return [CalendarReminderRow.model_validate(r) for r in data]

    async def claim_reminder_for_sending(
        self, reminder: CalendarReminderRow
    ) -> CalendarReminderRow | None:
        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("calendar_reminders")
                .update(
                    {
                        "status": CalendarReminderStatus.SENDING.value,
                        "attempt_count": reminder.attempt_count + 1,
                    }
                )
                .eq("id", str(reminder.id))
                .eq("user_id", str(reminder.user_id))
                .in_("status", ["pending", "failed"])
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return CalendarReminderRow.model_validate(data[0]) if data else None

    async def mark_reminder_sent(
        self,
        reminder_id: UUID | str,
        user_id: UUID | str,
        *,
        telegram_message_id: int | None,
    ) -> None:
        now_iso = datetime.now(UTC).isoformat()

        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("calendar_reminders")
                .update(
                    {
                        "status": CalendarReminderStatus.SENT.value,
                        "sent_at": now_iso,
                        "telegram_message_id": telegram_message_id,
                    }
                )
                .eq("id", str(reminder_id))
                .eq("user_id", str(user_id))
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        await self._execute_with_retry(_query)

    async def mark_reminder_failed(
        self, reminder_id: UUID | str, user_id: UUID | str, error: str
    ) -> None:
        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("calendar_reminders")
                .update(
                    {
                        "status": CalendarReminderStatus.FAILED.value,
                        "last_failure": error[:400],
                    }
                )
                .eq("id", str(reminder_id))
                .eq("user_id", str(user_id))
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        await self._execute_with_retry(_query)

    async def cancel_pending_reminders(self, user_id: UUID | str, google_event_id: str) -> int:
        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("calendar_reminders")
                .update({"status": CalendarReminderStatus.CANCELLED.value})
                .eq("user_id", str(user_id))
                .eq("google_event_id", google_event_id)
                .in_("status", ["pending", "failed"])
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return len(data)

    async def expire_overdue_30m_reminders(self, now: datetime) -> int:
        """Mark overdue 30-minute reminders as expired once the meeting has started."""

        async def _query() -> list[dict[str, Any]]:
            res = (
                await self.client.table("calendar_reminders")
                .update({"status": CalendarReminderStatus.EXPIRED.value})
                .eq("reminder_type", CalendarReminderType.PRE_MEETING_30M.value)
                .in_("status", ["pending", "failed"])
                .lte("event_start_at", now.isoformat())
                .execute()
            )
            return cast(list[dict[str, Any]], res.data)

        data = await self._execute_with_retry(_query)
        return len(data)
