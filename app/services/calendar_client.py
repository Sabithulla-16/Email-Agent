"""Google Calendar API v3 async client wrapper."""

from __future__ import annotations

import asyncio
import threading
from datetime import datetime
from typing import Any, cast

import structlog
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import Resource, build
from googleapiclient.errors import HttpError

from app.core.errors import ExternalServiceError

logger = structlog.get_logger("app.services.calendar_client")


class CalendarPermissionError(ExternalServiceError):
    """Raised when the user's OAuth token lacks Google Calendar permissions (401/403)."""


class CalendarClient:
    """Async wrapper around Google Calendar v3 API using asyncio.to_thread."""

    def __init__(self, access_token: str, *, request_timeout: float = 15.0) -> None:
        self.access_token = access_token
        self.request_timeout = request_timeout
        self._thread_local = threading.local()

    def _get_service(self) -> Resource:
        service: Resource | None = getattr(self._thread_local, "service", None)
        if service is None:
            creds = Credentials(token=self.access_token)  # type: ignore[no-untyped-call]
            service = build("calendar", "v3", credentials=creds, cache_discovery=True)
            self._thread_local.service = service
        return service

    async def list_events_in_window(
        self,
        time_min: datetime,
        time_max: datetime,
        *,
        calendar_id: str = "primary",
        max_results: int = 25,
    ) -> list[dict[str, Any]]:
        """List non-cancelled events overlapping [time_min, time_max] sorted chronologically."""

        def _sync_list() -> list[dict[str, Any]]:
            service = self._get_service()
            res = (
                service.events()
                .list(
                    calendarId=calendar_id,
                    timeMin=time_min.isoformat(),
                    timeMax=time_max.isoformat(),
                    singleEvents=True,
                    orderBy="startTime",
                    maxResults=max_results,
                )
                .execute()
            )
            items = cast(list[dict[str, Any]], res.get("items", []) or [])
            return [ev for ev in items if ev.get("status") != "cancelled"]

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(_sync_list),
                timeout=self.request_timeout,
            )
        except HttpError as err:
            status_code = getattr(getattr(err, "resp", None), "status", 0)
            if status_code in (401, 403):
                raise CalendarPermissionError(
                    "Google Calendar permission missing or expired. Run /reconnect."
                ) from err
            logger.error("calendar_list_events_failed", status=status_code, error=str(err))
            raise ExternalServiceError(f"Calendar list events failed: {err}") from err
        except (TimeoutError, OSError) as exc:
            raise ExternalServiceError(f"Calendar list events timed out: {exc}") from exc

    async def get_event(
        self, event_id: str, *, calendar_id: str = "primary"
    ) -> dict[str, Any] | None:
        """Fetch a single event by Google Calendar event ID; returns None if deleted/404."""

        def _sync_get() -> dict[str, Any]:
            service = self._get_service()
            return cast(
                dict[str, Any],
                service.events().get(calendarId=calendar_id, eventId=event_id).execute(),
            )

        try:
            ev = await asyncio.wait_for(
                asyncio.to_thread(_sync_get),
                timeout=self.request_timeout,
            )
            if ev.get("status") == "cancelled":
                return None
            return ev
        except HttpError as err:
            status_code = getattr(getattr(err, "resp", None), "status", 0)
            if status_code in (404, 410):
                return None
            if status_code in (401, 403):
                raise CalendarPermissionError(
                    "Google Calendar permission missing or expired. Run /reconnect."
                ) from err
            raise ExternalServiceError(f"Calendar get event failed: {err}") from err

    async def create_event(
        self,
        *,
        title: str,
        start_at: datetime,
        end_at: datetime,
        timezone_str: str = "Asia/Kolkata",
        description: str = "",
        location: str = "",
        calendar_id: str = "primary",
    ) -> dict[str, Any]:
        """Create a Google Calendar event with title, start/end datetime, and timezone."""
        body: dict[str, Any] = {
            "summary": title,
            "start": {"dateTime": start_at.isoformat(), "timeZone": timezone_str},
            "end": {"dateTime": end_at.isoformat(), "timeZone": timezone_str},
        }
        if description:
            body["description"] = description
        if location:
            body["location"] = location

        def _sync_create() -> dict[str, Any]:
            service = self._get_service()
            return cast(
                dict[str, Any],
                service.events().insert(calendarId=calendar_id, body=body).execute(),
            )

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(_sync_create),
                timeout=self.request_timeout,
            )
        except HttpError as err:
            status_code = getattr(getattr(err, "resp", None), "status", 0)
            if status_code in (401, 403):
                raise CalendarPermissionError(
                    "Google Calendar permission missing or expired. Run /reconnect."
                ) from err
            logger.error("calendar_create_event_failed", status=status_code, error=str(err))
            raise ExternalServiceError(f"Calendar event creation failed: {err}") from err
        except (TimeoutError, OSError) as exc:
            raise ExternalServiceError(f"Calendar event creation timed out: {exc}") from exc
