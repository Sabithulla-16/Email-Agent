"""Gmail API client running synchronous google-api-python-client calls in asyncio.to_thread."""

import asyncio
import threading
from typing import Any, cast

import structlog
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import Resource, build
from googleapiclient.errors import HttpError

from app.core.errors import ExternalServiceError, NotFoundError

logger = structlog.get_logger("app.services.gmail_client")


class HistoryExpiredError(Exception):
    """Raised when Gmail history ID is outdated and returns 404."""


class DeliveryAmbiguousError(ExternalServiceError):
    """Raised when a Gmail send timed out or had an ambiguous network/5xx outcome."""


class GmailClient:
    """Async wrapper around Google Gmail API client."""

    def __init__(self, access_token: str, *, request_timeout: float = 20.0) -> None:
        self.access_token = access_token
        self.request_timeout = request_timeout
        self._thread_local = threading.local()

    def _get_service(self) -> Resource:
        # googleapiclient/httplib2 is not thread-safe; keep one Resource per worker thread.
        service: Resource | None = getattr(self._thread_local, "service", None)
        if service is None:
            creds = Credentials(token=self.access_token)  # type: ignore[no-untyped-call]
            service = build("gmail", "v1", credentials=creds, cache_discovery=True)
            self._thread_local.service = service
        return service

    async def list_messages(
        self,
        query: str = "",
        max_results: int = 50,
        page_token: str | None = None,
    ) -> dict[str, Any]:
        """Fetch list of message metadata matching query."""

        def _sync_list() -> dict[str, Any]:
            service = self._get_service()
            params: dict[str, Any] = {
                "userId": "me",
                "maxResults": min(max_results, 100),
                "q": query,
            }
            if page_token:
                params["pageToken"] = page_token
            return cast(dict[str, Any], service.users().messages().list(**params).execute())

        try:
            return await asyncio.to_thread(_sync_list)
        except HttpError as err:
            logger.error("gmail_list_messages_failed", error=str(err))
            raise ExternalServiceError(f"Gmail list messages failed: {err}") from err

    async def get_message(self, message_id: str) -> dict[str, Any]:
        """Fetch full MIME structure of a single email message."""

        def _sync_get() -> dict[str, Any]:
            service = self._get_service()
            res = (
                service.users().messages().get(userId="me", id=message_id, format="full").execute()
            )
            return cast(dict[str, Any], res)

        try:
            return await asyncio.to_thread(_sync_get)
        except HttpError as err:
            if err.resp.status == 404:
                raise NotFoundError(f"Gmail message {message_id} not found") from err
            logger.error("gmail_get_message_failed", msg_id=message_id, error=str(err))
            raise ExternalServiceError(f"Gmail get message failed: {err}") from err

    async def list_history(
        self,
        start_history_id: str,
        max_results: int = 100,
    ) -> dict[str, Any]:
        """Perform incremental sync via Gmail history.list.

        Raises HistoryExpiredError if the history ID is older than ~30 days (404).
        """

        def _sync_history() -> dict[str, Any]:
            service = self._get_service()
            res = (
                service.users()
                .history()
                .list(
                    userId="me",
                    startHistoryId=start_history_id,
                    maxResults=max_results,
                    historyTypes=["messageAdded"],
                )
                .execute()
            )
            return cast(dict[str, Any], res)

        try:
            return await asyncio.to_thread(_sync_history)
        except HttpError as err:
            if err.resp.status == 404:
                logger.info("gmail_history_id_expired", start_history_id=start_history_id)
                raise HistoryExpiredError("Gmail history ID expired") from err
            logger.error("gmail_history_list_failed", error=str(err))
            raise ExternalServiceError(f"Gmail history sync failed: {err}") from err

    async def send_raw_message(self, raw_b64: str, thread_id: str | None = None) -> dict[str, Any]:
        """Send an RFC 2822 base64url encoded MIME message with bounded timeout.

        Raises DeliveryAmbiguousError on timeouts, network errors, or 5xx/429 responses
        where Gmail may still have accepted the message.
        """

        def _sync_send() -> dict[str, Any]:
            service = self._get_service()
            body: dict[str, Any] = {"raw": raw_b64}
            if thread_id:
                body["threadId"] = thread_id
            return cast(
                dict[str, Any],
                service.users().messages().send(userId="me", body=body).execute(),
            )

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(_sync_send),
                timeout=self.request_timeout,
            )
        except (TimeoutError, OSError) as exc:
            logger.warning("gmail_send_message_ambiguous_timeout", error=str(exc))
            raise DeliveryAmbiguousError(f"Gmail send timed out or dropped: {exc}") from exc
        except HttpError as err:
            status_code = getattr(getattr(err, "resp", None), "status", 0)
            if status_code >= 500 or status_code == 429:
                logger.warning("gmail_send_message_ambiguous_http", status=status_code)
                raise DeliveryAmbiguousError(
                    f"Gmail send returned ambiguous HTTP {status_code}: {err}"
                ) from err
            logger.error("gmail_send_message_failed", status=status_code, error=str(err))
            raise ExternalServiceError(f"Gmail message send failed: {err}") from err

    async def find_sent_message(
        self,
        *,
        idempotency_key: str,
        recipient: str | None = None,
        thread_id: str | None = None,
        max_results: int = 15,
    ) -> str | None:
        """Search Gmail Sent folder for a message matching our X-Idempotency-Key header."""
        query_parts = ["in:sent"]
        if recipient:
            query_parts.append(f"to:{recipient}")
        query = " ".join(query_parts)

        def _sync_find() -> str | None:
            service = self._get_service()
            list_params: dict[str, Any] = {
                "userId": "me",
                "labelIds": ["SENT"],
                "maxResults": max_results,
                "q": query,
            }
            if thread_id:
                list_params["q"] = "in:sent"
            listed = service.users().messages().list(**list_params).execute()
            messages = listed.get("messages", []) or []
            for msg_stub in messages:
                msg_id = msg_stub.get("id")
                if not msg_id:
                    continue
                if thread_id and msg_stub.get("threadId") and msg_stub.get("threadId") != thread_id:
                    continue
                meta = (
                    service.users()
                    .messages()
                    .get(
                        userId="me",
                        id=msg_id,
                        format="metadata",
                        metadataHeaders=["X-Idempotency-Key"],
                    )
                    .execute()
                )
                headers = meta.get("payload", {}).get("headers", []) or []
                for h in headers:
                    if (
                        str(h.get("name", "")).lower() == "x-idempotency-key"
                        and str(h.get("value", "")).strip() == idempotency_key
                    ):
                        return str(msg_id)
            return None

        try:
            return await asyncio.wait_for(
                asyncio.to_thread(_sync_find),
                timeout=self.request_timeout,
            )
        except Exception as exc:
            logger.warning("gmail_reconcile_lookup_failed", error=str(exc))
            raise DeliveryAmbiguousError(f"Gmail sent lookup failed: {exc}") from exc

    async def archive_message(self, message_id: str) -> dict[str, Any]:
        """Remove INBOX label from a Gmail message to archive it."""

        def _sync_archive() -> dict[str, Any]:
            service = self._get_service()
            return cast(
                dict[str, Any],
                service.users()
                .messages()
                .modify(userId="me", id=message_id, body={"removeLabelIds": ["INBOX"]})
                .execute(),
            )

        try:
            return await asyncio.to_thread(_sync_archive)
        except HttpError as err:
            logger.error("gmail_archive_message_failed", msg_id=message_id, error=str(err))
            raise ExternalServiceError(f"Gmail archive message failed: {err}") from err

    async def mark_as_read(self, message_id: str) -> dict[str, Any]:
        """Remove UNREAD label from a single Gmail message."""

        def _sync_mark() -> dict[str, Any]:
            service = self._get_service()
            return cast(
                dict[str, Any],
                service.users()
                .messages()
                .modify(userId="me", id=message_id, body={"removeLabelIds": ["UNREAD"]})
                .execute(),
            )

        try:
            return await asyncio.to_thread(_sync_mark)
        except HttpError as err:
            logger.error("gmail_mark_read_failed", msg_id=message_id, error=str(err))
            raise ExternalServiceError(f"Gmail mark read failed: {err}") from err

    async def batch_mark_as_read(self, message_ids: list[str]) -> int:
        """Remove UNREAD label from multiple Gmail messages in one batchModify call."""
        clean_ids = [mid for mid in message_ids if mid]
        if not clean_ids:
            return 0

        def _sync_batch() -> None:
            service = self._get_service()
            for i in range(0, len(clean_ids), 1000):
                chunk = clean_ids[i : i + 1000]
                service.users().messages().batchModify(
                    userId="me",
                    body={"ids": chunk, "removeLabelIds": ["UNREAD"]},
                ).execute()

        try:
            await asyncio.to_thread(_sync_batch)
            return len(clean_ids)
        except HttpError as err:
            logger.error("gmail_batch_mark_read_failed", count=len(clean_ids), error=str(err))
            raise ExternalServiceError(f"Gmail batch mark read failed: {err}") from err

    async def trash_message(self, message_id: str) -> dict[str, Any]:
        """Move a Gmail message to Trash."""

        def _sync_trash() -> dict[str, Any]:
            service = self._get_service()
            return cast(
                dict[str, Any],
                service.users().messages().trash(userId="me", id=message_id).execute(),
            )

        try:
            return await asyncio.to_thread(_sync_trash)
        except HttpError as err:
            logger.error("gmail_trash_message_failed", msg_id=message_id, error=str(err))
            raise ExternalServiceError(f"Gmail trash message failed: {err}") from err
