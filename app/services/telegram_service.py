"""Telegram bot service orchestrating account linking, commands, callbacks, and voice revisions."""

import contextlib
import hashlib
import hmac
import inspect
import re
import secrets
import time
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import structlog

from app.core.config import Settings, get_settings
from app.core.errors import ConflictError, UnauthorizedError, ValidationError
from app.db.repos.draft_repo import DraftRepo
from app.db.repos.email_repo import EmailRepo
from app.db.repos.telegram_repo import TelegramRepo
from app.db.repos.user_repo import UserRepo
from app.models.db import DraftStatus, UserUpdate
from app.models.telegram_card import (
    CardField,
    CardItem,
    CardPriority,
    TelegramCard,
    decode_uuid_b62,
    encode_uuid_b62,
)
from app.queue.redis import get_redis
from app.services.approval_service import ApprovalService
from app.services.auth_service import AuthService
from app.services.card_renderer import render_card
from app.services.card_sanitizer import clip_text, sanitize_llm_text
from app.services.digest_service import DigestService
from app.services.followup_service import FollowupService
from app.services.gmail_client import GmailClient
from app.services.groq_service import GroqService
from app.services.inbox_qa import InboxQAService
from app.services.notification_service import NotificationService
from app.services.response_engine import (
    build_answer_card,
    build_confirmation_card,
    build_error_card,
    build_info_card,
    build_new_email_card,
    build_reminder_card,
    build_summary_card,
)
from app.services.scheduled_email_service import (
    ScheduledEmailService,
    parse_schedule_time,
)
from app.services.scheduler_runner import run_direct_sync_cycle
from app.services.telegram_client import (
    TelegramClient,
    escape_html,
)
from app.services.unsubscribe_service import UnsubscribeService
from app.services.voice_service import (
    VOICE_PRESETS,
    is_voice_enabled,
    resolve_voice_name,
)

logger = structlog.get_logger("app.services.telegram")

_START_MESSAGE_IDS: dict[int, int] = {}
_PENDING_COMPOSE_STATES: dict[int, dict[str, Any]] = {}
_PENDING_SCHEDULE_STATES: dict[int, dict[str, Any]] = {}
_PENDING_SCHEDULE_EDIT_STATES: dict[int, dict[str, Any]] = {}
_PENDING_CALENDAR_CREATE_STATES: dict[int, dict[str, Any]] = {}
_PENDING_CALENDAR_EDIT_STATES: dict[int, dict[str, Any]] = {}
_LAST_FIND_QUERY: dict[int, str] = {}
EMAIL_REGEX = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")


def extract_email_address(text: str) -> str | None:
    match = EMAIL_REGEX.search(text)
    return match.group(0) if match else None


async def save_start_message_id(chat_id: int, message_id: int) -> None:
    """Track the 'Connect Gmail' message ID so it can be deleted after OAuth login."""
    _START_MESSAGE_IDS[chat_id] = message_id
    try:
        redis = get_redis()
        if redis:
            await redis.set(f"tg:start_msg:{chat_id}", str(message_id), ex=86400)
    except Exception:
        pass


async def get_start_message_id(chat_id: int) -> int | None:
    """Retrieve the 'Connect Gmail' message ID for cleanup."""
    try:
        redis = get_redis()
        if redis:
            val = await redis.get(f"tg:start_msg:{chat_id}")
            if val:
                return int(val)
    except Exception:
        pass
    return _START_MESSAGE_IDS.get(chat_id)


class TelegramService:
    """Processes Telegram webhooks, links accounts, executes callbacks, and handles voice notes."""

    def __init__(
        self,
        telegram_repo: TelegramRepo,
        user_repo: UserRepo,
        email_repo: EmailRepo,
        draft_repo: DraftRepo,
        approval_service: ApprovalService,
        notification_service: NotificationService,
        telegram_client: TelegramClient | None = None,
        groq_service: GroqService | None = None,
        auth_service: Any | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.telegram_repo = telegram_repo
        self.user_repo = user_repo
        self.email_repo = email_repo
        self.draft_repo = draft_repo
        self.approval_service = approval_service
        self.notification_service = notification_service
        self.auth_service = auth_service or getattr(approval_service, "auth_service", None)
        self.settings = settings or get_settings()
        self.telegram_client = telegram_client or TelegramClient(
            telegram_repo=telegram_repo, settings=self.settings
        )
        self.groq_service = groq_service or GroqService(settings=self.settings)

    # -------------------------------------------------------------------------
    # Account Linking
    # -------------------------------------------------------------------------
    async def create_link_deep_link(self, user_id: UUID | str) -> str:
        """Generate single-use linking token and deep link URL."""
        raw_token = secrets.token_hex(24)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        expires_at = datetime.now(UTC) + timedelta(minutes=10)

        await self.telegram_repo.create_link_token(
            token_hash=token_hash,
            user_id=user_id,
            expires_at=expires_at,
        )

        bot_username = self.settings.TELEGRAM_BOT_USERNAME
        return f"https://t.me/{bot_username}?start={raw_token}"

    def verify_webhook_secret(self, header_token: str | None) -> None:
        """Constant-time verification of Telegram webhook secret token."""
        expected = self.settings.TELEGRAM_WEBHOOK_SECRET.get_secret_value()
        if not header_token or not hmac.compare_digest(header_token, expected):
            raise UnauthorizedError("Invalid Telegram webhook secret header")

    # -------------------------------------------------------------------------
    # Webhook Dispatcher & Deduplication
    # -------------------------------------------------------------------------
    async def is_update_duplicate(self, update_id: int) -> bool:
        """Fast-path check in Redis for already-completed or currently-locked update_id."""
        redis = get_redis()
        if not redis:
            return False
        try:
            done = await redis.get(f"tg:update:done:{update_id}")
            if done in ("1", b"1"):
                logger.debug("telegram_duplicate_update_skipped", update_id=update_id)
                return True
            locked = await redis.set(f"tg:update:lock:{update_id}", "1", ex=120, nx=True)
            if not locked:
                logger.debug("telegram_concurrent_update_skipped", update_id=update_id)
                return True
        except Exception as exc:
            logger.warning("telegram_dedup_redis_unavailable", update_id=update_id, error=str(exc))
        return False

    @staticmethod
    def _is_permanent_update_error(exc: Exception) -> bool:
        """Distinguish permanent payload/validation errors from transient infra failures."""
        from pydantic import ValidationError as PydanticValidationError

        if isinstance(
            exc, (ValidationError, PydanticValidationError, ValueError, KeyError, TypeError)
        ):
            return True
        if type(exc).__name__ == "HTTPStatusError":
            code = getattr(getattr(exc, "response", None), "status_code", None)
            if isinstance(code, int):
                return 400 <= code < 500 and code != 429
        return False

    async def process_webhook_update(
        self, update: dict[str, Any], *, raise_on_transient: bool = False
    ) -> None:
        """Deduplicate updates by update_id, track state, and route to handler."""
        update_id = update.get("update_id")
        if not update_id:
            return

        if await self.is_update_duplicate(update_id):
            return

        redis = get_redis()
        lock_key = f"tg:update:lock:{update_id}"
        done_key = f"tg:update:done:{update_id}"
        db_claimed = False

        try:
            if inspect.iscoroutinefunction(getattr(self.telegram_repo, "claim_update", None)):
                try:
                    claim_res = await self.telegram_repo.claim_update(update_id)
                    if claim_res in ("already_completed", "in_progress"):
                        logger.debug(
                            "telegram_db_update_skipped",
                            update_id=update_id,
                            reason=claim_res,
                        )
                        return
                    db_claimed = True
                except Exception as db_exc:
                    logger.warning(
                        "telegram_claim_update_failed",
                        update_id=update_id,
                        error=str(db_exc),
                    )
                    if redis is None and raise_on_transient:
                        raise

            # Enforce private-chat-only authorization on all updates (messages & callbacks)
            chat: dict[str, Any] | None = None
            if "callback_query" in update:
                chat = update["callback_query"].get("message", {}).get("chat")
            elif "message" in update:
                chat = update["message"].get("chat")

            if not chat or chat.get("type") != "private":
                logger.warning(
                    "telegram_non_private_chat_rejected",
                    update_id=update_id,
                    chat_type=chat.get("type") if isinstance(chat, dict) else None,
                )
                if db_claimed and inspect.iscoroutinefunction(
                    getattr(self.telegram_repo, "mark_update_completed", None)
                ):
                    with suppress(Exception):
                        await self.telegram_repo.mark_update_completed(update_id)
                return

            # Route update
            if "callback_query" in update:
                await self._handle_callback_query(update["callback_query"])
            elif "message" in update:
                await self._handle_message(update["message"])

            if db_claimed and inspect.iscoroutinefunction(
                getattr(self.telegram_repo, "mark_update_completed", None)
            ):
                with suppress(Exception):
                    await self.telegram_repo.mark_update_completed(update_id)
            if redis:
                with suppress(Exception):
                    await redis.set(done_key, "1", ex=86400)
                    await redis.delete(lock_key)
        except Exception as exc:
            if redis:
                with suppress(Exception):
                    await redis.delete(lock_key)
            is_permanent = self._is_permanent_update_error(exc)
            if db_claimed and inspect.iscoroutinefunction(
                getattr(self.telegram_repo, "mark_update_failed", None)
            ):
                with suppress(Exception):
                    await self.telegram_repo.mark_update_failed(
                        update_id, str(exc), permanent=is_permanent
                    )
            if is_permanent:
                logger.error(
                    "telegram_webhook_permanent_failure",
                    update_id=update_id,
                    error=str(exc),
                )
                if inspect.iscoroutinefunction(
                    getattr(self.telegram_repo, "record_dead_letter", None)
                ):
                    with suppress(Exception):
                        await self.telegram_repo.record_dead_letter(
                            update_id=update_id,
                            payload=update,
                            error_type=type(exc).__name__,
                            error_detail=str(exc),
                        )
                return

            logger.exception(
                "telegram_webhook_update_failed",
                update_id=update_id,
                error=str(exc),
            )
            if raise_on_transient:
                raise

    # -------------------------------------------------------------------------
    # Structured Card Helpers & Paginated List Builder
    # -------------------------------------------------------------------------
    async def send_card(
        self,
        chat_id: int,
        card: TelegramCard,
        message_id: int | None = None,
    ) -> dict[str, Any] | None:
        """Render a TelegramCard and send or edit the Telegram message."""
        text, reply_markup = render_card(card)
        if message_id is not None:
            edited = await self.telegram_client.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=reply_markup or {"inline_keyboard": []},
            )
            if edited is not None:
                return edited
        return await self.telegram_client.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=reply_markup,
        )

    async def send_reminder_for_email(
        self,
        chat_id: int,
        email: Any,
        summary_text: str = "",
        time_str: str = "",
    ) -> dict[str, Any] | None:
        """Send a snoozed/follow-up reminder card with Snooze and Open buttons."""
        card = build_reminder_card(
            email_id=email.id,
            sender=email.sender,
            subject=email.subject,
            time_str=time_str,
            summary=summary_text or getattr(email, "snippet", "") or "",
        )
        return await self.send_card(chat_id, card)

    async def _build_paginated_list_card(
        self,
        user_id: UUID | str,
        list_kind: str,
        page: int = 1,
        query: str = "",
    ) -> TelegramCard:
        """Build a paginated 5-items/page summary card from DB rows."""
        items: list[CardItem] = []
        title = "Inbox Summary"
        summary = ""
        show_actions = True

        if list_kind in ("digest", "inbox"):
            title = "Inbox Digest" if list_kind == "digest" else "Recent Inbox"
            emails = await self.email_repo.list_by_user(user_id=user_id, limit=25)
            for em in emails:
                items.append(
                    CardItem(
                        id=encode_uuid_b62(em.id),
                        sender=em.sender,
                        subject=em.subject,
                        snippet=em.snippet or "",
                        priority="high" if "important" in (em.labels or []) else "medium",
                    )
                )
            summary = f"{len(items)} email(s) loaded." if items else "No recent emails found."

        elif list_kind == "urgent":
            title = "Urgent Emails"
            emails = await self.email_repo.list_by_user(user_id=user_id, limit=30)
            urgent = [
                e
                for e in emails
                if "urgent" in (e.subject or "").lower() or "important" in (e.labels or [])
            ]
            for em in urgent:
                items.append(
                    CardItem(
                        id=encode_uuid_b62(em.id),
                        sender=em.sender,
                        subject=em.subject,
                        snippet=em.snippet or "",
                        priority="high",
                    )
                )
            summary = (
                f"{len(items)} urgent email(s) found."
                if items
                else "No urgent unread emails detected."
            )
            show_actions = bool(items)

        elif list_kind == "followups":
            title = "Tracked Commitments & Follow-ups"
            followup_svc = FollowupService()
            commitments = await followup_svc.list_open_commitments(user_id)
            open_followups = await followup_svc.list_open_followups(user_id)
            for idx, c in enumerate(commitments[:15]):
                due = str(c.get("due_date", "Pending"))
                promise = str(c.get("promise", ""))
                cid = str(c.get("email_id") or f"c{idx}")
                items.append(
                    CardItem(
                        id=cid[:32],
                        sender="Commitment",
                        subject=promise,
                        snippet="",
                        priority="medium",
                        meta=f"Due: {due}",
                    )
                )
            for idx, f in enumerate(open_followups[:15]):
                due = str(f.get("due_at") or "Pending")[:10]
                subj = str(f.get("subject") or "Follow-up")
                recip = str(f.get("recipient") or "")
                fid = str(f.get("email_id") or f"f{idx}")
                items.append(
                    CardItem(
                        id=fid[:32],
                        sender=recip or "Follow-up",
                        subject=subj,
                        snippet="",
                        priority="medium",
                        meta=f"Follow-up due: {due}",
                    )
                )
            summary = (
                f"{len(items)} open commitment(s) and follow-up(s)."
                if items
                else "No open promises or follow-ups detected."
            )
            show_actions = False

        elif list_kind == "find":
            title = f'Search: "{clip_text(query, 40)}"' if query else "Search Results"
            if query:
                qa_svc = InboxQAService(
                    email_repo=self.email_repo,
                    settings=self.settings,
                    auth_service=self.auth_service,
                )
                hits = await qa_svc.search_emails(user_id=user_id, query=query, limit=25)
                for h in hits:
                    date_part = str(h.get("received_at") or "")[:10]
                    items.append(
                        CardItem(
                            id=str(h.get("email_id") or h.get("id") or "hit")[:32],
                            sender=str(h.get("sender") or ""),
                            subject=str(h.get("subject") or ""),
                            snippet=sanitize_llm_text(str(h.get("summary") or "")),
                            priority="medium",
                            meta=date_part,
                        )
                    )
            summary = (
                f"{len(items)} matching email(s)."
                if items
                else f"No emails found matching {query or 'query'}."
            )
            show_actions = False

        return build_summary_card(
            title=title,
            summary=summary,
            items=items,
            page=page,
            list_kind=list_kind,
            inbox_id=encode_uuid_b62(user_id),
            show_actions=show_actions,
        )

    # -------------------------------------------------------------------------
    # Callback Query Handler (Single-Use Inline Buttons)
    # -------------------------------------------------------------------------
    async def _handle_callback_query(self, query: dict[str, Any]) -> None:
        token = query.get("data", "")
        callback_id = str(query.get("id") or "")
        chat_id = query.get("message", {}).get("chat", {}).get("id")
        message_id = query.get("message", {}).get("message_id")

        if not token or not chat_id:
            return

        if token.startswith("deleteaccount:"):
            if callback_id:
                await self.telegram_client.answer_callback_query(callback_id)
            link = await self.telegram_repo.get_link_by_chat_id(chat_id)
            if not link:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text="✕ Your Telegram account is not linked.",
                )
                return
            choice = token.split(":", 1)[1]
            if choice == "confirm":
                from app.api.v1.account import delete_user_account_data

                await delete_user_account_data(
                    user_id=link.user_id,
                    user_repo=self.user_repo,
                    auth_service=self.approval_service.auth_service,
                )
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "✓ <b>Account Deleted.</b>\n\n"
                        "Your Google token has been revoked and all emails, drafts, rules, "
                        "and account data have been permanently deleted."
                    ),
                )
            else:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text="Account deletion cancelled. Your data remains intact.",
                )
            return

        # Per-user action callbacks (unsub, nudge, cancel_sched, sched_preview, sched_edit, cal_*)
        if (
            token.startswith("unsub:")
            or token.startswith("nudge:")
            or token.startswith("cancel_sched:")
            or token.startswith("sched_preview:")
            or token.startswith("sched_edit:")
            or token.startswith("cal_approve:")
            or token.startswith("cal_edit:")
            or token.startswith("cal_skip:")
            or token.startswith("cal_brief:")
            or token.startswith("cal_emails:")
        ):
            if callback_id:
                await self.telegram_client.answer_callback_query(callback_id)
            link = await self.telegram_repo.get_link_by_chat_id(chat_id)
            if not link:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text="✕ Your Telegram account is not linked.",
                )
                return
            if token.startswith("cal_"):
                await self._handle_calendar_callback(
                    chat_id=chat_id,
                    message_id=message_id,
                    user_id=link.user_id,
                    token=token,
                )
                return
            if token.startswith("sched_preview:"):
                await self._handle_schedule_preview_callback(
                    chat_id=chat_id,
                    message_id=message_id,
                    user_id=link.user_id,
                    action=token.split(":", 1)[1],
                )
                return
            if token.startswith("sched_edit:"):
                parts = token.split(":", 2)
                if len(parts) == 3:
                    _, field_kind, sched_id = parts
                    _PENDING_COMPOSE_STATES.pop(chat_id, None)
                    _PENDING_SCHEDULE_STATES.pop(chat_id, None)
                    _PENDING_SCHEDULE_EDIT_STATES[chat_id] = {
                        "user_id": link.user_id,
                        "scheduled_id": sched_id,
                        "field": field_kind,
                        "created_at": time.time(),
                    }
                    prompts = {
                        "content": (
                            "✎ <b>Edit Scheduled Content</b>\n\n"
                            "Reply with your new message/notes or revision instruction "
                            "(or /cancel to abort):"
                        ),
                        "recipient": (
                            "✎ <b>Edit Scheduled Recipient</b>\n\n"
                            "Reply with the new recipient email address "
                            "(e.g. <code>colleague@company.com</code>, or /cancel to abort):"
                        ),
                        "time": (
                            "◷ <b>Reschedule Send Time (IST)</b>\n\n"
                            "Reply with the new time (e.g. <code>in 45m</code>, "
                            "<code>21:30</code>, <code>tomorrow 09:00</code>, or /cancel):"
                        ),
                    }
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text=prompts.get(field_kind, "Reply with the updated value:"),
                    )
                return
            action_kind, target_id = token.split(":", 1)
            if action_kind == "cancel_sched":
                sched_svc = ScheduledEmailService(settings=self.settings)
                cancelled = await sched_svc.cancel_scheduled_email(
                    user_id=link.user_id, scheduled_id=target_id
                )
                txt = (
                    "✓ <b>Scheduled email cancelled.</b>"
                    if cancelled
                    else "› Scheduled email was already sent or cancelled."
                )
                await self.telegram_client.send_message(chat_id=chat_id, text=txt)
                return
            if action_kind == "unsub":
                auth_svc = self.auth_service or AuthService(
                    user_repo=self.user_repo, settings=self.settings
                )
                unsub_svc = UnsubscribeService(email_repo=self.email_repo, auth_service=auth_svc)
                res = await unsub_svc.unsubscribe_and_archive(
                    user_id=link.user_id, email_id=target_id
                )
                sender_lbl = escape_html(str(res.get("sender") or "Sender"))
                archived = res.get("archived_count", 0)
                status_note = (
                    "Unsubscribed &amp; archived"
                    if res.get("unsubscribed") and archived > 0
                    else ("Unsubscribed" if res.get("unsubscribed") else "Archived from inbox")
                )
                msg = f"✓ <b>{status_note}:</b> {sender_lbl} ({archived} email(s) archived)."
                unsub_markup: dict[str, Any] | None = None
                if res.get("archive_permission_missing"):
                    base = self.settings.PUBLIC_BASE_URL.rstrip("/")
                    reconnect_url = f"{base}/api/v1/auth/google?chat_id={chat_id}"
                    msg += (
                        "\n\n› <i>Your current Gmail token doesn't have archive permission yet. "
                        "Tap below once to reconnect Gmail with archive access:</i>"
                    )
                    unsub_markup = {
                        "inline_keyboard": [[{"text": "⟡ Reconnect Gmail", "url": reconnect_url}]]
                    }
                await self.telegram_client.send_message(
                    chat_id=chat_id, text=msg, reply_markup=unsub_markup
                )
            elif action_kind == "nudge":
                email = await self.email_repo.get_by_id(target_id, link.user_id)
                if not email or str(email.user_id) != str(link.user_id):
                    await self.telegram_client.send_message(
                        chat_id=chat_id, text="✕ Email not found."
                    )
                    return
                await self._execute_custom_draft_creation(
                    chat_id=chat_id,
                    user_id=link.user_id,
                    recipient=email.sender_email,
                    instruction=f"Write a polite follow-up nudge regarding: {email.subject}",
                )
            return

        # Undo Send callback: undo_send:<pending_send_id>
        if token.startswith("undo_send:"):
            pending_send_id = token.split(":", 1)[1].strip()
            link = await self.telegram_repo.get_link_by_chat_id(chat_id)
            if not link:
                if callback_id:
                    await self.telegram_client.answer_callback_query(
                        callback_id, "Account not linked."
                    )
                return
            if callback_id:
                await self.telegram_client.answer_callback_query(callback_id)
            try:
                cancelled, _ = await self.approval_service.cancel_pending_send(
                    pending_send_id=pending_send_id,
                    user_id=link.user_id,
                )
                result_text = (
                    "Sending cancelled. Your email is still saved in Drafts."
                    if cancelled
                    else "Too late to undo — this email is already being sent or has been sent."
                )
            except Exception:
                result_text = "Could not cancel pending send. Use /pending to check Drafts."
            if message_id:
                await self.telegram_client.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=result_text,
                    reply_markup=None,
                )
            else:
                await self.telegram_client.send_message(chat_id=chat_id, text=result_text)
            return

        # Pagination callback: page:<list_kind>:<page>
        if token.startswith("page:"):
            parts = token.split(":", 2)
            if len(parts) == 3 and parts[2].isdigit():
                _, list_kind, page_str = parts
                link = await self.telegram_repo.get_link_by_chat_id(chat_id)
                if not link:
                    if callback_id:
                        await self.telegram_client.answer_callback_query(
                            callback_id, "Account not linked."
                        )
                    return
                card = await self._build_paginated_list_card(
                    user_id=link.user_id,
                    list_kind=list_kind,
                    page=int(page_str),
                    query=_LAST_FIND_QUERY.get(chat_id, ""),
                )
                await self.send_card(chat_id, card, message_id=message_id)
                if callback_id:
                    await self.telegram_client.answer_callback_query(callback_id)
            return

        # Standardized card action callbacks: action:<b62_id_or_id>
        if ":" in token and token.split(":", 1)[0] in (
            "reply",
            "reply_now",
            "summarize",
            "archive",
            "delete",
            "snooze",
            "open",
            "view",
            "send",
            "edit",
            "regenerate",
            "discard",
            "undo",
            "retry",
            "open_inbox",
            "mark_all_read",
        ):
            await self._handle_card_action_callback(
                chat_id=chat_id,
                message_id=message_id,
                callback_id=callback_id,
                token=token,
            )
            return

        # Atomically consume single-use callback token
        consumed = await self.telegram_repo.consume_callback_token(token, chat_id)
        if not consumed:
            if callback_id:
                await self.telegram_client.answer_callback_query(
                    callback_id, "This action expired."
                )
            await self.send_card(
                chat_id,
                build_error_card(
                    title="Action Expired",
                    summary="This action button has expired or was already used.",
                ),
            )
            return

        draft_id = consumed.draft_id
        user_id = consumed.user_id
        action = consumed.action

        try:
            if callback_id:
                await self.telegram_client.answer_callback_query(callback_id)
            if action == "approve":
                delay = getattr(self.settings, "EMAIL_UNDO_SEND_DELAY_SECONDS", 10)
                can_schedule_undo = (
                    delay > 0
                    and getattr(self.approval_service, "delivery_repo", None) is not None
                    and inspect.iscoroutinefunction(
                        getattr(self.approval_service, "schedule_undoable_send", None)
                    )
                )
                if can_schedule_undo:
                    pending = await self.approval_service.schedule_undoable_send(
                        draft_id,
                        user_id,
                        telegram_chat_id=chat_id,
                        telegram_message_id=message_id,
                    )
                    from app.queue.redis import get_arq_pool

                    arq_pool = get_arq_pool()
                    enqueued = False
                    if arq_pool is not None:
                        try:
                            await arq_pool.enqueue_job(
                                "execute_pending_send_job",
                                str(pending.id),
                                str(user_id),
                                _job_id=f"pending_send_{pending.id}",
                                _defer_by=timedelta(seconds=delay),
                            )
                            enqueued = True
                        except Exception as exc:
                            logger.warning("undo_send_arq_enqueue_failed", error=str(exc))

                    if not enqueued:
                        import asyncio

                        async def _local_delayed_send(pid: Any, uid: Any, wait_s: int) -> None:
                            await asyncio.sleep(wait_s)
                            try:
                                res = await self.approval_service.execute_pending_send(pid, uid)
                                if res is not None and message_id:
                                    await self.telegram_client.edit_message_text(
                                        chat_id=chat_id,
                                        message_id=message_id,
                                        text="Draft Approved and Sent via Gmail.",
                                        reply_markup=None,
                                    )
                            except Exception as exc:
                                logger.warning("local_delayed_send_failed", error=str(exc))

                        asyncio.create_task(_local_delayed_send(pending.id, user_id, delay))

                    undo_markup = {
                        "inline_keyboard": [
                            [{"text": "Undo", "callback_data": f"undo_send:{pending.id}"}]
                        ]
                    }
                    sched_text = f"Email scheduled to send in {delay} seconds."
                    if message_id:
                        edited = await self.telegram_client.edit_message_text(
                            chat_id=chat_id,
                            message_id=message_id,
                            text=sched_text,
                            reply_markup=undo_markup,
                        )
                        if not edited:
                            await self.telegram_client.send_message(
                                chat_id=chat_id, text=sched_text, reply_markup=undo_markup
                            )
                    else:
                        await self.telegram_client.send_message(
                            chat_id=chat_id, text=sched_text, reply_markup=undo_markup
                        )
                else:
                    await self.approval_service.approve_and_send(draft_id, user_id)
                    if message_id:
                        await self.telegram_client.edit_message_text(
                            chat_id=chat_id,
                            message_id=message_id,
                            text="Draft Approved and Sent via Gmail.",
                            reply_markup=None,
                        )

            elif action == "reject":
                await self.approval_service.reject_draft(draft_id, user_id)
                if message_id:
                    await self.telegram_client.edit_message_text(
                        chat_id=chat_id,
                        message_id=message_id,
                        text="✕ <b>Draft Rejected and Cancelled.</b>",
                        reply_markup=None,
                    )

            elif action.startswith("tone:"):
                tone_name = action.split(":", 1)[1]
                revised_draft, new_version = await self.approval_service.revise_draft(
                    draft_id=draft_id,
                    user_id=user_id,
                    instruction="",
                    tone=tone_name,
                )
                email = await self.email_repo.get_by_id(revised_draft.email_id, user_id)
                if email and message_id:
                    # Update message with revised body and refresh inline buttons
                    await self._render_updated_draft_message(
                        chat_id=chat_id,
                        message_id=message_id,
                        user_id=user_id,
                        draft=revised_draft,
                        version=new_version,
                        email=email,
                    )

            elif action == "revise":
                # Set pending interaction for custom instruction or voice note
                await self.telegram_repo.set_pending_interaction(
                    chat_id=chat_id,
                    user_id=user_id,
                    draft_id=draft_id,
                    interaction_type="revision_instruction",
                    expires_at=datetime.now(UTC) + timedelta(minutes=15),
                )
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text="✎ <b>Please reply with revision instructions</b> (or send a voice note).",
                )

        except Exception as exc:
            logger.exception(
                "telegram_callback_action_failed",
                action=action,
                draft_id=str(draft_id),
                error=str(exc),
            )
            await self.send_card(
                chat_id,
                build_error_card(
                    title="Action Failed",
                    summary="Could not complete that action. Please try again or use /pending.",
                ),
            )

    @staticmethod
    def _resolve_callback_uuid(raw_id: str) -> str:
        """Decode a 22-char base62 UUID or return raw_id as-is."""
        if len(raw_id) == 22:
            try:
                return str(decode_uuid_b62(raw_id))
            except ValueError:
                pass
        return raw_id

    async def _handle_card_action_callback(
        self,
        *,
        chat_id: int,
        message_id: int | None,
        callback_id: str,
        token: str,
    ) -> None:
        """Handle standardized action:<id> inline card buttons."""
        action, raw_id = token.split(":", 1)
        link = await self.telegram_repo.get_link_by_chat_id(chat_id)
        if not link:
            if callback_id:
                await self.telegram_client.answer_callback_query(
                    callback_id, "This action expired."
                )
            return

        target_id = self._resolve_callback_uuid(raw_id)
        user_id = link.user_id

        try:
            if action in ("send", "approve"):
                await self.approval_service.approve_and_send(target_id, user_id)
                await self.send_card(
                    chat_id,
                    build_confirmation_card(
                        title="Email Sent",
                        summary="Your approved reply was sent via Gmail.",
                    ),
                    message_id=message_id,
                )
            elif action == "discard":
                await self.approval_service.reject_draft(target_id, user_id)
                await self.send_card(
                    chat_id,
                    build_confirmation_card(
                        title="Draft Discarded",
                        summary="The draft reply was cancelled.",
                    ),
                    message_id=message_id,
                )
            elif action == "edit":
                await self.telegram_repo.set_pending_interaction(
                    chat_id=chat_id,
                    user_id=user_id,
                    draft_id=target_id,
                    interaction_type="revision_instruction",
                    expires_at=datetime.now(UTC) + timedelta(minutes=15),
                )
                await self.send_card(
                    chat_id,
                    build_info_card(
                        title="Edit Draft",
                        summary="Reply with revision instructions or send a voice note.",
                    ),
                )
            elif action == "regenerate":
                revised, new_ver = await self.approval_service.revise_draft(
                    draft_id=target_id,
                    user_id=user_id,
                    instruction="Regenerate a clearer, concise version.",
                    tone="shorter",
                )
                email = await self.email_repo.get_by_id(revised.email_id, user_id)
                if email and message_id:
                    await self._render_updated_draft_message(
                        chat_id=chat_id,
                        message_id=message_id,
                        user_id=user_id,
                        draft=revised,
                        version=new_ver,
                        email=email,
                    )
            elif action in ("reply", "reply_now"):
                email = await self.email_repo.get_by_id(target_id, user_id)
                if not email:
                    if callback_id:
                        await self.telegram_client.answer_callback_query(
                            callback_id, "This action expired."
                        )
                    return
                await self._execute_custom_draft_creation(
                    chat_id=chat_id,
                    user_id=user_id,
                    recipient=email.sender_email,
                    instruction=f"Write a helpful reply regarding: {email.subject}",
                )
            elif action in ("summarize", "open", "view"):
                email = await self.email_repo.get_by_id(target_id, user_id)
                if not email:
                    if callback_id:
                        await self.telegram_client.answer_callback_query(
                            callback_id, "This action expired."
                        )
                    return
                prio: CardPriority = "high" if "important" in (email.labels or []) else "medium"
                await self.send_card(
                    chat_id,
                    build_new_email_card(
                        email_id=email.id,
                        sender=email.sender,
                        subject=email.subject,
                        summary=email.snippet or email.body_clean[:280],
                        priority=prio,
                    ),
                )
            elif action in ("archive", "delete"):
                email = await self.email_repo.get_by_id(target_id, user_id)
                if not email:
                    if callback_id:
                        await self.telegram_client.answer_callback_query(
                            callback_id, "This action expired."
                        )
                    return
                auth_svc = self.auth_service or getattr(self.approval_service, "auth_service", None)
                if auth_svc and getattr(email, "gmail_msg_id", None):
                    access_token = await auth_svc.get_valid_access_token(user_id)
                    gmail = GmailClient(access_token)
                    if action == "archive":
                        await gmail.archive_message(email.gmail_msg_id)
                    else:
                        await gmail.trash_message(email.gmail_msg_id)
                await self.send_card(
                    chat_id,
                    build_confirmation_card(
                        title="Archived" if action == "archive" else "Moved to Trash",
                        summary=f"Updated: {email.subject}",
                    ),
                    message_id=message_id,
                )
            elif action == "snooze":
                snooze_until = datetime.now(UTC) + timedelta(hours=2)
                await self.user_repo.upsert_notification_prefs(
                    user_id, {"snoozed_until": snooze_until.isoformat()}
                )
                await self.send_card(
                    chat_id,
                    build_confirmation_card(
                        title="Snoozed for 2 Hours",
                        summary="You will be reminded again in 2 hours.",
                    ),
                )
            elif action == "open_inbox":
                card = await self._build_paginated_list_card(user_id=user_id, list_kind="inbox")
                await self.send_card(chat_id, card)
            elif action == "mark_all_read":
                emails = await self.email_repo.list_by_user(user_id=user_id, limit=50)
                unread_emails = [
                    e
                    for e in emails
                    if getattr(e, "gmail_msg_id", None) and "UNREAD" in (e.labels or [])
                ]
                unread_ids = [e.gmail_msg_id for e in unread_emails]
                auth_svc = self.auth_service or getattr(self.approval_service, "auth_service", None)
                marked_count = 0
                if auth_svc and unread_ids:
                    access_token = await auth_svc.get_valid_access_token(user_id)
                    gmail = GmailClient(access_token)
                    marked_count = await gmail.batch_mark_as_read(unread_ids)
                    if marked_count > 0 and hasattr(self.email_repo, "mark_emails_read"):
                        await self.email_repo.mark_emails_read(user_id, unread_emails)
                await self.send_card(
                    chat_id,
                    build_confirmation_card(
                        title="Marked as Read",
                        summary=(
                            f"Marked {marked_count} email(s) as read in Gmail."
                            if marked_count > 0
                            else "No unread emails found to mark as read."
                        ),
                    ),
                )
            elif action == "undo":
                await self.send_card(
                    chat_id,
                    build_info_card(
                        title="Undo",
                        summary="Use /pending or /scheduled to review or adjust items.",
                    ),
                )
            elif action == "retry":
                await self.send_card(
                    chat_id,
                    build_info_card(
                        title="Retry",
                        summary="Please re-run the command (e.g. /sync, /digest, or /ask).",
                    ),
                )

            if callback_id:
                await self.telegram_client.answer_callback_query(callback_id)
        except Exception as exc:
            logger.exception("card_action_callback_failed", action=action, error=str(exc))
            if callback_id:
                await self.telegram_client.answer_callback_query(
                    callback_id, "This action expired."
                )
            await self.send_card(
                chat_id,
                build_error_card(
                    title="Action Failed",
                    summary="Could not complete that action. Please try again.",
                ),
            )

    # -------------------------------------------------------------------------
    # Message Handler (Commands, Text Replies, Voice Notes)
    # -------------------------------------------------------------------------
    async def _handle_message(self, message: dict[str, Any]) -> None:
        chat_id = message.get("chat", {}).get("id")
        if not chat_id:
            return

        text = message.get("text", "").strip()
        voice = message.get("voice")

        # 1. Voice Note Handling
        if voice:
            await self._handle_voice_note(chat_id, voice)
            return

        # 2. Command Processing
        if text.startswith("/"):
            # Automatically delete messages containing sensitive API keys for privacy
            if text.startswith("/setkey") and message.get("message_id"):
                with contextlib.suppress(Exception):
                    await self.telegram_client.delete_message(
                        chat_id=chat_id, message_id=int(message["message_id"])
                    )
            await self._handle_command(chat_id, text)
            return

        # Helper to ensure in-flight states belong to a still-active Telegram link
        async def _verify_active_link(expected_user_id: Any) -> bool:
            active_link = await self.telegram_repo.get_link_by_chat_id(chat_id)
            if not active_link or getattr(active_link, "is_active", True) is False:
                return False
            return str(active_link.user_id) == str(expected_user_id)

        # 3. In-flight /create compose state processing (e.g. user answering recipient)
        compose_state = _PENDING_COMPOSE_STATES.get(chat_id)
        if compose_state and (time.time() - compose_state.get("created_at", 0) < 600):
            if not await _verify_active_link(compose_state["user_id"]):
                _PENDING_COMPOSE_STATES.pop(chat_id, None)
            else:
                if "recipient" not in compose_state:
                    found_email = extract_email_address(text)
                    if found_email:
                        _PENDING_COMPOSE_STATES.pop(chat_id, None)
                        await self._execute_custom_draft_creation(
                            chat_id=chat_id,
                            user_id=compose_state["user_id"],
                            recipient=found_email,
                            instruction=compose_state["instruction"],
                        )
                        return
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text=(
                            "! <i>Please enter a valid recipient email address "
                            "(e.g. <code>colleague@example.com</code>). "
                            "Or send /cancel to abort.</i>"
                        ),
                    )
                    return
                if "instruction" not in compose_state:
                    _PENDING_COMPOSE_STATES.pop(chat_id, None)
                    await self._execute_custom_draft_creation(
                        chat_id=chat_id,
                        user_id=compose_state["user_id"],
                        recipient=compose_state["recipient"],
                        instruction=text,
                    )
                    return

        # 3.3 In-flight /event interactive creation or edit state
        cal_create_state = _PENDING_CALENDAR_CREATE_STATES.get(chat_id)
        if cal_create_state and (time.time() - cal_create_state.get("created_at", 0) < 600):
            if not await _verify_active_link(cal_create_state["user_id"]):
                _PENDING_CALENDAR_CREATE_STATES.pop(chat_id, None)
            else:
                _PENDING_CALENDAR_CREATE_STATES.pop(chat_id, None)
                await self._propose_manual_calendar_event(
                    chat_id=chat_id,
                    user_id=cal_create_state["user_id"],
                    raw_text=text,
                )
                return

        cal_edit_state = _PENDING_CALENDAR_EDIT_STATES.get(chat_id)
        if cal_edit_state and (time.time() - cal_edit_state.get("created_at", 0) < 600):
            if not await _verify_active_link(cal_edit_state["user_id"]):
                _PENDING_CALENDAR_EDIT_STATES.pop(chat_id, None)
            else:
                _PENDING_CALENDAR_EDIT_STATES.pop(chat_id, None)
                await self._apply_calendar_event_edit(
                    chat_id=chat_id,
                    user_id=cal_edit_state["user_id"],
                    event_id=cal_edit_state["event_id"],
                    raw_text=text,
                )
                return

        # 3.4 In-flight post-schedule edit state (/manage -> edit content/recipient/time)
        edit_state = _PENDING_SCHEDULE_EDIT_STATES.get(chat_id)
        if edit_state and (time.time() - edit_state.get("created_at", 0) < 900):
            if not await _verify_active_link(edit_state["user_id"]):
                _PENDING_SCHEDULE_EDIT_STATES.pop(chat_id, None)
            else:
                await self._apply_scheduled_edit(chat_id=chat_id, edit_state=edit_state, text=text)
                return

        # 3.5 In-flight /schedule 3-step & preview state (content -> recipient -> timing -> review)
        sched_state = _PENDING_SCHEDULE_STATES.get(chat_id)
        if (
            sched_state
            and (time.time() - sched_state.get("created_at", 0) < 900)
            and not await _verify_active_link(sched_state["user_id"])
        ):
            _PENDING_SCHEDULE_STATES.pop(chat_id, None)
            sched_state = None
        if sched_state and (time.time() - sched_state.get("created_at", 0) < 900):
            if sched_state.get("stage") == "review" and sched_state.get("awaiting_revision"):
                sched_state["awaiting_revision"] = False
                await self._revise_schedule_preview(
                    chat_id=chat_id,
                    user_id=sched_state["user_id"],
                    instruction=text,
                )
                return
            if "content" not in sched_state:
                sched_state["content"] = text
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "▸ <b>Step 2 of 3 — Recipient</b>\n\n"
                        "Who should receive this email?\n"
                        "Reply with their email address (e.g. <code>colleague@company.com</code>):"
                    ),
                )
                return
            if "recipient" not in sched_state:
                found_email = extract_email_address(text)
                if not found_email:
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text=(
                            "✕ <i>Please enter a valid email address "
                            "(e.g. <code>colleague@company.com</code>), or /cancel to abort.</i>"
                        ),
                    )
                    return
                sched_state["recipient"] = found_email
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "▸ <b>Step 3 of 3 — Send Time (IST)</b>\n\n"
                        "When should I send it? Examples:\n"
                        "• <code>in 30m</code>  or  <code>in 2h</code>\n"
                        "• <code>21:30</code>  or  <code>9:30 pm</code>\n"
                        "• <code>tomorrow 09:00</code>  or  <code>2026-11-26 14:00</code>"
                    ),
                )
                return
            if "scheduled_at" not in sched_state:
                user_obj = await self.user_repo.get_by_id(sched_state["user_id"])
                user_tz = (
                    user_obj.timezone
                    if user_obj and user_obj.timezone and user_obj.timezone != "UTC"
                    else "Asia/Kolkata"
                )
                parsed_dt = parse_schedule_time(text, user_timezone=user_tz)
                if not parsed_dt:
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text=(
                            "✕ <i>Could not understand that time or it is in the past.</i>\n"
                            "Try <code>in 30m</code>, <code>21:30</code>, "
                            "<code>tomorrow 09:00</code>, or /cancel to abort."
                        ),
                    )
                    return

                await self._finalize_scheduled_email(
                    chat_id=chat_id,
                    user_id=sched_state["user_id"],
                    recipient=sched_state["recipient"],
                    notes=sched_state["content"],
                    scheduled_at=parsed_dt,
                    user_tz=user_tz,
                )
                return

        # 4. Pending Interaction Processing (e.g. revision text reply)
        pending = await self.telegram_repo.get_and_clear_pending_interaction(chat_id)
        if (
            pending
            and pending.type == "revision_instruction"
            and await _verify_active_link(pending.user_id)
        ):
            await self._apply_text_revision(
                chat_id=chat_id,
                user_id=pending.user_id,
                draft_id=pending.draft_id,
                instruction=text,
            )
            return

        # 4. Natural Language Assistant (Email Q&A + Command Suggestion) for linked users
        link = await self.telegram_repo.get_link_by_chat_id(chat_id)
        if link and len(text) >= 3:
            if not await self._ensure_user_groq_key(chat_id, link.user_id):
                return
            await self._handle_inbox_qa(chat_id, link.user_id, text, free_text=True)
            return

        # Fallback greeting
        await self.telegram_client.send_message(
            chat_id=chat_id,
            text=(
                "Type /help to see all commands, /pending for drafts, "
                "or simply ask me any question about your emails!"
            ),
        )

    async def _ensure_user_groq_key(self, chat_id: int, user_id: UUID | str) -> bool:
        """Require a personal Groq API key (/setkey) before activating email/AI features."""
        get_user_fn = getattr(self.user_repo, "get_by_id", None)
        if not inspect.iscoroutinefunction(get_user_fn):
            return True
        user = await get_user_fn(user_id)
        if user is None or not hasattr(user, "prefs"):
            return True
        if user.prefs and user.prefs.get("groq_api_key_encrypted"):
            return True
        await self.telegram_client.send_message(
            chat_id=chat_id,
            text=(
                "▸ <b>Groq API Key Required</b>\n\n"
                "To activate your AI email assistant, set your personal Groq API key first:\n\n"
                "<code>/setkey gsk_your_key_here</code>\n\n"
                "<i>Get a free key in 30 seconds at https://console.groq.com/keys</i>\n"
                "<i>Your key is encrypted with AES-256-GCM and your message is deleted "
                "immediately.</i>"
            ),
        )
        return False

    async def _handle_inbox_qa(
        self,
        chat_id: int,
        user_id: UUID | str,
        query: str,
        free_text: bool = False,
    ) -> None:
        """Answer inbox questions or suggest matching bot commands for free-form text."""
        status_msg = await self.telegram_client.send_message(
            chat_id=chat_id,
            text="▸ <i>Checking your emails...</i>" if not free_text else "▸ <i>Thinking...</i>",
        )
        msg_id = status_msg.get("message_id") if isinstance(status_msg, dict) else None
        try:
            qa_svc = InboxQAService(
                email_repo=self.email_repo,
                settings=self.settings,
                auth_service=self.auth_service,
            )
            if free_text:
                result = await qa_svc.answer_free_text(user_id=user_id, query=query)
            else:
                result = await qa_svc.answer_question(user_id=user_id, query=query)
            answer = result.get("answer", "")
            citations = result.get("citations", [])

            citation_fields = [
                CardField(
                    label=f"Source {idx + 1}",
                    value=f"{c.get('subject', 'Email')} ({c.get('sender', 'Unknown')})",
                )
                for idx, c in enumerate(citations[:3])
            ]

            if msg_id:
                await self.telegram_client.delete_message(chat_id=chat_id, message_id=msg_id)

            await self.send_card(
                chat_id,
                build_answer_card(
                    title="Inbox Answer",
                    body=answer or "I couldn't find a matching answer in your recent emails.",
                    fields=citation_fields,
                ),
            )
        except Exception as exc:
            if msg_id:
                await self.telegram_client.delete_message(chat_id=chat_id, message_id=msg_id)
            logger.exception("telegram_qa_failed", query=query, error=str(exc))
            await self.send_card(
                chat_id,
                build_error_card(
                    title="Question Failed",
                    summary="Could not process your question right now. Please try again.",
                ),
            )

    # -------------------------------------------------------------------------
    # Command Router
    # -------------------------------------------------------------------------
    async def _handle_command(self, chat_id: int, command_text: str) -> None:
        parts = command_text.split()
        cmd = parts[0].lower()

        # Check existing chat linkage
        link = await self.telegram_repo.get_link_by_chat_id(chat_id)

        # Handle /start with or without token
        if cmd == "/start":
            if len(parts) > 1:
                token_param = parts[1].strip()
                token_hash = hashlib.sha256(token_param.encode("utf-8")).hexdigest()
                user_id = await self.telegram_repo.consume_link_token(token_hash)
                if user_id:
                    if link and link.is_active and str(link.user_id) != str(user_id):
                        await self.telegram_client.send_message(
                            chat_id=chat_id,
                            text=(
                                "✕ <b>This Telegram chat is already linked to another "
                                "account.</b>\n"
                                "Run /disconnect first before linking a different account."
                            ),
                        )
                        return
                    try:
                        await self.telegram_repo.link_chat(user_id=user_id, chat_id=chat_id)
                    except ConflictError:
                        await self.telegram_client.send_message(
                            chat_id=chat_id,
                            text=(
                                "✕ <b>This Telegram chat is already linked to another "
                                "account.</b>\n"
                                "Run /disconnect first before linking a different account."
                            ),
                        )
                        return
                    user = await self.user_repo.get_by_id(user_id)
                    has_key = bool(user and user.prefs and user.prefs.get("groq_api_key_encrypted"))
                    if not has_key:
                        await self.telegram_client.send_message(
                            chat_id=chat_id,
                            text=(
                                "✦ <b>Account successfully linked!</b>\n\n"
                                "▸ <b>Final Step: Set your Groq API Key</b>\n"
                                "To enable AI email analysis and reply drafts on your own quota, "
                                "enter your Groq API key:\n\n"
                                "<code>/setkey gsk_your_key_here</code>\n\n"
                                "<i>(Get a free key at https://console.groq.com/keys)</i>\n"
                                "<i>Your key is encrypted with AES-256 and your message is "
                                "deleted immediately for privacy.</i>"
                            ),
                        )
                    else:
                        await self.telegram_client.send_message(
                            chat_id=chat_id,
                            text=(
                                "✦ <b>Account successfully linked!</b>\n\n"
                                "You will receive email summaries and draft approvals here.\n"
                                "Type /help to view all bot commands."
                            ),
                        )
                else:
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text="✕ <b>Link expired or invalid.</b> Please generate a new link.",
                    )
            elif link and getattr(link, "is_active", False) is True:
                user = await self.user_repo.get_by_id(link.user_id)
                user_email = user.email if user else "your Gmail"
                user_name = user.name if user and user.name else "there"
                has_key = bool(user and user.prefs and user.prefs.get("groq_api_key_encrypted"))
                key_line = (
                    "• /setkey — Set personal Groq API key\n"
                    if not has_key
                    else "• /mykey — View Groq API key status\n"
                )
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        f"✦ <b>Welcome back, {escape_html(user_name)}!</b>\n\n"
                        f"Your Telegram is already linked to "
                        f"<code>{escape_html(user_email)}</code>.\n\n"
                        f"<b>Quick Actions:</b>\n"
                        f"• /pending — Review drafts awaiting approval\n"
                        f"• /sync — Pull new emails immediately\n"
                        f"• /digest — Generate your daily digest\n"
                        f"• /urgent — View urgent unread emails\n"
                        f"{key_line}"
                        f"• /help — View all commands\n\n"
                        f"<i>You can also ask me any question about your inbox directly!</i>"
                    ),
                )
            else:
                base = self.settings.PUBLIC_BASE_URL.rstrip("/")
                link_token = self.approval_service.auth_service.create_telegram_link_token(chat_id)
                connect_url = f"{base}/api/v1/auth/google?link_token={link_token}"
                reply_markup = {
                    "inline_keyboard": [
                        [
                            {
                                "text": "⟡ Connect Gmail",
                                "url": connect_url,
                            }
                        ]
                    ]
                }
                sent_msg = await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "✦ <b>Welcome to Email Agent!</b>\n\n"
                        "I am your personal AI email assistant. I summarize unread emails, "
                        "draft replies in your voice, and send only with your approval.\n\n"
                        "To get started, please connect your Gmail account:"
                    ),
                    reply_markup=reply_markup,
                )
                if isinstance(sent_msg, dict) and sent_msg.get("message_id"):
                    await save_start_message_id(chat_id, int(sent_msg["message_id"]))
            return

        # Authenticate existing linked user for subsequent commands
        if not link:
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=(
                    "! Your Telegram account is not linked. "
                    "Run /start to connect your Gmail account."
                ),
            )
            return

        user_id = link.user_id

        _SETUP_COMMANDS = {
            "/start",
            "/setkey",
            "/mykey",
            "/removekey",
            "/help",
            "/reconnect",
            "/disconnect",
            "/deleteaccount",
            "/settings",
            "/signature",
            "/voice",
            "/cancel",
            "/snooze",
            "/mute",
        }
        if cmd not in _SETUP_COMMANDS and not await self._ensure_user_groq_key(chat_id, user_id):
            return

        if cmd == "/setkey":
            if len(parts) < 2:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "› <b>How to set your Groq API key:</b>\n\n"
                        "Send: <code>/setkey gsk_your_groq_key_here</code>\n\n"
                        "<i>(You can get a free key in 30 seconds at https://console.groq.com/keys)</i>\n"
                        "<i>Your key is encrypted with AES-256 and your message is "
                        "automatically deleted for privacy.</i>"
                    ),
                )
                return

            raw_key = parts[1].strip()
            status_msg = await self.telegram_client.send_message(
                chat_id=chat_id,
                text="◷ <i>Validating and securely encrypting your Groq API key...</i>",
            )
            status_id = status_msg.get("message_id") if isinstance(status_msg, dict) else None

            try:
                auth_svc = self.auth_service or getattr(self.approval_service, "auth_service", None)
                if not auth_svc:
                    auth_svc = AuthService(user_repo=self.user_repo, settings=self.settings)

                masked = await auth_svc.set_user_groq_api_key(user_id, raw_key)
                if status_id:
                    await self.telegram_client.delete_message(
                        chat_id=chat_id, message_id=int(status_id)
                    )

                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "✓ <b>Groq API Key Configured Successfully!</b>\n\n"
                        f"• Key: <code>{masked}</code>\n"
                        f"• Encryption: <b>AES-256-GCM</b>\n\n"
                        "All email summaries, triage analysis, and reply drafts will now run "
                        "on your dedicated Groq quota.\n"
                        "Use /mykey to view status or /removekey to delete it."
                    ),
                )
            except Exception as exc:
                if status_id:
                    await self.telegram_client.delete_message(
                        chat_id=chat_id, message_id=int(status_id)
                    )
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=f"✕ <b>Failed to set Groq key:</b> {escape_html(str(exc))}",
                )

        elif cmd == "/mykey":
            auth_svc = self.auth_service or getattr(self.approval_service, "auth_service", None)
            if not auth_svc:
                auth_svc = AuthService(user_repo=self.user_repo, settings=self.settings)

            key_status = await auth_svc.get_user_groq_key_status(user_id)
            if key_status.get("has_key"):
                masked = key_status.get("masked_key", "Configured")
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "▸ <b>Your Groq API Key:</b>\n\n"
                        f"• Status: <b>Active</b>\n"
                        f"• Key: <code>{masked}</code>\n\n"
                        "To update it, send: <code>/setkey gsk_...</code>\n"
                        "To remove it, send: /removekey"
                    ),
                )
            else:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "› <b>No Personal Groq API Key Configured</b>\n\n"
                        "Currently using default system tier.\n\n"
                        "To connect your own dedicated Groq quota, send:\n"
                        "<code>/setkey gsk_your_key_here</code>\n\n"
                        "<i>(Get a free key at https://console.groq.com/keys)</i>"
                    ),
                )

        elif cmd == "/removekey":
            auth_svc = self.auth_service or getattr(self.approval_service, "auth_service", None)
            if not auth_svc:
                auth_svc = AuthService(user_repo=self.user_repo, settings=self.settings)
            await auth_svc.remove_user_groq_api_key(user_id)
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text="✕ <b>Personal Groq API Key Removed.</b> Reverted to system default.",
            )

        elif cmd == "/disconnect":
            await self.telegram_repo.deactivate_chat(chat_id)
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=(
                    "✕ <b>Telegram disconnected.</b> Notifications have been stopped.\n"
                    "Run /start whenever you want to reconnect."
                ),
            )

        elif cmd == "/deleteaccount":
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=(
                    "⚠ <b>Delete Account &amp; All Data?</b>\n\n"
                    "This will permanently delete your synced emails, drafts, rules, "
                    "sessions, and encrypted tokens, and revoke Google OAuth access.\n\n"
                    "This action cannot be undone."
                ),
                reply_markup={
                    "inline_keyboard": [
                        [
                            {
                                "text": "Yes, Delete Everything",
                                "callback_data": "deleteaccount:confirm",
                            },
                            {"text": "Cancel", "callback_data": "deleteaccount:cancel"},
                        ]
                    ]
                },
            )

        elif cmd == "/reconnect":
            base = self.settings.PUBLIC_BASE_URL.rstrip("/")
            link_token = self.approval_service.auth_service.create_telegram_link_token(chat_id)
            connect_url = f"{base}/api/v1/auth/google?link_token={link_token}"
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=(
                    "▸ <b>Reconnect Gmail</b>\n\n"
                    "Tap the button below to re-authorize your Gmail account and grant "
                    "updated permissions (including archiving):"
                ),
                reply_markup={
                    "inline_keyboard": [[{"text": "⟡ Reconnect Gmail", "url": connect_url}]]
                },
            )

        elif cmd == "/create":
            _PENDING_SCHEDULE_STATES.pop(chat_id, None)
            _PENDING_SCHEDULE_EDIT_STATES.pop(chat_id, None)
            rest = command_text[len(cmd) :].strip()
            if not rest:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "✎ <b>Compose a New Email Draft</b>\n\n"
                        "Give me the recipient and your rough notes, and I will compose a "
                        "polished draft for your review.\n\n"
                        "<b>Format:</b>\n"
                        "<code>/create &lt;recipient_email&gt; &lt;your notes&gt;</code>\n\n"
                        "<b>Example:</b>\n"
                        "<code>/create sarah@company.com Review design draft by 3pm</code>\n\n"
                        "<i>(You can also just send: <code>/create Tell her I'll be late</code> "
                        "and I will ask you for the email address!)</i>"
                    ),
                )
                return

            recipient = extract_email_address(rest)
            if not recipient:
                # User provided instructions but missed the recipient
                _PENDING_COMPOSE_STATES[chat_id] = {
                    "instruction": rest,
                    "user_id": user_id,
                    "created_at": time.time(),
                }
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "▸ <b>Recipient Needed</b>\n\n"
                        "Who should I send this email to?\n\n"
                        "Please reply with the recipient's email address "
                        "(e.g. <code>colleague@example.com</code>):"
                    ),
                )
                return

            # Strip recipient from instructions
            cleaned_instruction = EMAIL_REGEX.sub("", rest).strip()
            cleaned_instruction = re.sub(
                r"(?i)^(to|recipient|sender)\s*:\s*", "", cleaned_instruction
            ).strip()

            if not cleaned_instruction:
                # User gave only recipient
                _PENDING_COMPOSE_STATES[chat_id] = {
                    "recipient": recipient,
                    "user_id": user_id,
                    "created_at": time.time(),
                }
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        f"✎ <b>What would you like to say to "
                        f"<code>{escape_html(recipient)}</code>?</b>\n\n"
                        "Reply here with your rough notes or instructions, "
                        "and I will draft the email for you."
                    ),
                )
                return

            await self._execute_custom_draft_creation(
                chat_id=chat_id,
                user_id=user_id,
                recipient=recipient,
                instruction=cleaned_instruction,
            )

        elif cmd == "/cancel":
            if chat_id in _PENDING_COMPOSE_STATES:
                _PENDING_COMPOSE_STATES.pop(chat_id, None)
                await self.telegram_client.send_message(
                    chat_id=chat_id, text="✕ Draft creation cancelled."
                )
            elif (
                chat_id in _PENDING_CALENDAR_CREATE_STATES
                or chat_id in _PENDING_CALENDAR_EDIT_STATES
            ):
                _PENDING_CALENDAR_CREATE_STATES.pop(chat_id, None)
                _PENDING_CALENDAR_EDIT_STATES.pop(chat_id, None)
                await self.telegram_client.send_message(
                    chat_id=chat_id, text="✕ Calendar event action cancelled."
                )
            elif chat_id in _PENDING_SCHEDULE_STATES or chat_id in _PENDING_SCHEDULE_EDIT_STATES:
                _PENDING_SCHEDULE_STATES.pop(chat_id, None)
                _PENDING_SCHEDULE_EDIT_STATES.pop(chat_id, None)
                await self.telegram_client.send_message(
                    chat_id=chat_id, text="✕ Email scheduling cancelled."
                )
            else:
                await self.telegram_client.send_message(
                    chat_id=chat_id, text="› No active composition or schedule in progress."
                )

        elif cmd == "/schedule":
            _PENDING_COMPOSE_STATES.pop(chat_id, None)
            _PENDING_SCHEDULE_EDIT_STATES.pop(chat_id, None)
            rest = command_text[len(cmd) :].strip()
            if rest.lower() == "list":
                await self._send_scheduled_list(chat_id, user_id)
                return
            _PENDING_SCHEDULE_STATES[chat_id] = {
                "user_id": user_id,
                "created_at": time.time(),
            }
            if rest:
                _PENDING_SCHEDULE_STATES[chat_id]["content"] = rest
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "◷ <b>Schedule Email (2 of 3 — Recipient)</b>\n\n"
                        "Content saved. Who should receive this email?\n"
                        "Reply with their email address (e.g. <code>colleague@company.com</code>):"
                    ),
                )
            else:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "◷ <b>Schedule an Email (Step 1 of 3 — Content)</b>\n\n"
                        "What should this email say? Reply with your message or rough notes.\n"
                        "<i>(Use /scheduled to view pending emails, or /cancel to abort.)</i>"
                    ),
                )

        elif cmd in ("/scheduled", "/manage"):
            await self._send_scheduled_list(chat_id, user_id)

        elif cmd == "/pending":
            drafts = await self.draft_repo.list_by_user(
                user_id=user_id, status=DraftStatus.PENDING_APPROVAL.value, limit=5
            )
            if not drafts:
                await self.telegram_client.send_message(
                    chat_id=chat_id, text="No pending drafts waiting for approval."
                )
                return

            sent_count = 0
            suppressed_count = 0
            for d in drafts:
                try:
                    versions = await self.draft_repo.get_versions(d.id)
                    email = await self.email_repo.get_by_id(d.email_id, user_id)
                    if email and versions:
                        res = await self.notification_service.notify_new_draft(
                            draft=d,
                            version=versions[-1],
                            email=email,
                        )
                        if isinstance(res, dict) and res.get("status") == "suppressed":
                            suppressed_count += 1
                        elif isinstance(res, dict) and res.get("status") in (
                            "sent",
                            "delivered_telegram",
                        ):
                            sent_count += 1
                except Exception as exc:
                    logger.warning(
                        "pending_draft_notification_failed",
                        draft_id=str(d.id),
                        error=str(exc),
                    )
            if sent_count == 0:
                if suppressed_count > 0:
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text=(
                            f"You have {len(drafts)} pending draft(s), but notifications are "
                            "currently paused (quiet hours or snooze active)."
                        ),
                    )
                else:
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text="No pending drafts could be displayed right now.",
                    )

        elif cmd == "/urgent":
            card = await self._build_paginated_list_card(
                user_id=user_id, list_kind="urgent", page=1
            )
            await self.send_card(chat_id, card)

        elif cmd == "/snooze":
            import zoneinfo

            hours = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 2
            snooze_until = datetime.now(UTC) + timedelta(hours=hours)
            await self.user_repo.upsert_notification_prefs(
                user_id, {"snoozed_until": snooze_until.isoformat()}
            )
            ist_tz = zoneinfo.ZoneInfo("Asia/Kolkata")
            time_str = snooze_until.astimezone(ist_tz).strftime("%H:%M IST")
            await self.send_card(
                chat_id,
                build_confirmation_card(
                    title="Notifications Snoozed",
                    summary=f"Notifications snoozed for {hours} hours (until {time_str}).",
                ),
            )

        elif cmd == "/mute":
            snooze_until = datetime.now(UTC) + timedelta(hours=24)
            await self.user_repo.upsert_notification_prefs(
                user_id, {"snoozed_until": snooze_until.isoformat()}
            )
            await self.send_card(
                chat_id,
                build_confirmation_card(
                    title="Notifications Muted",
                    summary="Notifications muted for 24 hours.",
                ),
            )

        elif cmd == "/settings":
            prefs = await self.user_repo.get_notification_prefs(user_id)
            channel = prefs.channel if prefs else "telegram"
            quiet = (
                f"{prefs.quiet_start} - {prefs.quiet_end}"
                if prefs and prefs.quiet_start
                else "Not configured"
            )
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=(
                    f"◈ <b>Notification Settings:</b>\n\n"
                    f"• <b>Channel:</b> {channel}\n"
                    f"• <b>Quiet Hours:</b> {quiet}\n"
                    f"• <b>Minimal Mode:</b> {getattr(prefs, 'minimal_mode', False)}"
                ),
            )

        elif cmd == "/ask":
            query = " ".join(parts[1:]).strip()
            if not query:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "› <i>Please provide a question. Example:</i> "
                        "<code>/ask when is my meeting with Alex?</code>"
                    ),
                )
            else:
                await self._handle_inbox_qa(chat_id, user_id, query)

        elif cmd == "/sync":
            status_msg = await self.telegram_client.send_message(
                chat_id=chat_id,
                text="◷ <i>Synchronizing your inbox from Gmail...</i>",
            )
            msg_id = status_msg.get("message_id") if isinstance(status_msg, dict) else None
            try:
                cycle_res = await run_direct_sync_cycle(target_user_id=str(user_id))
                new_synced = cycle_res.get("new_emails_synced", 0)
                drafts_created = cycle_res.get("drafts_created", 0)
                if msg_id:
                    await self.telegram_client.delete_message(chat_id=chat_id, message_id=msg_id)

                lines = [
                    "✓ <b>Inbox Sync Complete!</b>\n",
                    f"• New emails synced: <b>{new_synced}</b>",
                    f"• Reply drafts ready: <b>{drafts_created}</b>",
                ]
                if drafts_created > 0:
                    lines.append("\nUse /pending to review and approve drafts.")

                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text="\n".join(lines),
                )
            except Exception as exc:
                if msg_id:
                    await self.telegram_client.delete_message(chat_id=chat_id, message_id=msg_id)
                logger.error("telegram_sync_command_failed", error=str(exc))
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=f"! Sync failed: {escape_html(str(exc))}",
                )

        elif cmd == "/digest":
            status_msg = await self.telegram_client.send_message(
                chat_id=chat_id,
                text="◈ <i>Compiling your daily email digest...</i>",
            )
            msg_id = status_msg.get("message_id") if isinstance(status_msg, dict) else None
            try:
                digest_svc = DigestService(
                    user_repo=self.user_repo,
                    email_repo=self.email_repo,
                    draft_repo=self.draft_repo,
                    telegram_repo=self.telegram_repo,
                    telegram_client=self.telegram_client,
                    auth_service=self.auth_service,
                    settings=self.settings,
                )
                res = await digest_svc.generate_and_dispatch_digest(user_id, force=True)
                if msg_id:
                    await self.telegram_client.delete_message(chat_id=chat_id, message_id=msg_id)
                if res.get("status") == "skipped":
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text=f"› Digest skipped: {res.get('reason', 'no recent activity')}",
                    )
            except Exception as exc:
                if msg_id:
                    await self.telegram_client.delete_message(chat_id=chat_id, message_id=msg_id)
                logger.error("telegram_digest_command_failed", error=str(exc))
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=f"! Digest failed: {escape_html(str(exc))}",
                )

        elif cmd in ("/followups", "/commitments"):
            try:
                card = await self._build_paginated_list_card(
                    user_id=user_id, list_kind="followups", page=1
                )
                await self.send_card(chat_id, card)
            except Exception as exc:
                logger.error("telegram_followups_command_failed", error=str(exc))
                await self.send_card(
                    chat_id,
                    build_error_card(
                        title="Commitments Unavailable",
                        summary=f"Could not list commitments: {exc}",
                    ),
                )

        elif cmd == "/radar":
            try:
                radar = await FollowupService().get_radar_summary(
                    user_id=user_id,
                    email_repo=self.email_repo,
                    draft_repo=self.draft_repo,
                    limit=5,
                )
                w_you = radar.get("waiting_on_you", [])
                w_others = radar.get("waiting_on_others", [])
                if not w_you and not w_others:
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text=(
                            "▪ <b>Decision &amp; Commitment Radar</b>\n\n"
                            "✓ All clear! No pending replies or open commitments."
                        ),
                    )
                    return

                lines = ["◈ <b>Decision &amp; Commitment Radar</b>\n"]
                buttons: list[list[dict[str, str]]] = []
                if w_you:
                    lines.append("▸ <b>People Waiting on You:</b>")
                    for item in w_you:
                        lines.append(
                            f"• <b>{escape_html(item['sender'])}</b>: "
                            f"{escape_html(item['subject'])}"
                        )
                    lines.append("")
                if w_others:
                    lines.append("▸ <b>Open Commitments &amp; Follow-ups:</b>")
                    for item in w_others:
                        lines.append(
                            f"• {escape_html(item['label'])} (Due: {escape_html(item['due_date'])})"
                        )
                        if item.get("email_id"):
                            buttons.append(
                                [
                                    {
                                        "text": f"▸ Draft Nudge: {item['label'][:24]}",
                                        "callback_data": f"nudge:{item['email_id']}",
                                    }
                                ]
                            )
                radar_markup = {"inline_keyboard": buttons} if buttons else None
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text="\n".join(lines),
                    reply_markup=radar_markup,
                )
            except Exception as exc:
                logger.error("telegram_radar_failed", error=str(exc))
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=f"! Could not load radar: {escape_html(str(exc))}",
                )

        elif cmd == "/unsubscribe":
            try:
                auth_svc = self.auth_service or AuthService(
                    user_repo=self.user_repo, settings=self.settings
                )
                unsub_svc = UnsubscribeService(email_repo=self.email_repo, auth_service=auth_svc)
                candidates = await unsub_svc.list_candidates(user_id=user_id, limit=5)
                if not candidates:
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text="✓ No newsletter or promo senders with unsubscribe links found.",
                    )
                    return

                lines = ["◈ <b>One-Tap Newsletter &amp; Promo Purge</b>\n"]
                buttons = []
                for c in candidates:
                    cnt = len(c.get("gmail_msg_ids", []))
                    lines.append(
                        f"• <b>{escape_html(c['sender'])}</b> "
                        f"(<code>{escape_html(c['sender_email'])}</code>) — {cnt} email(s)"
                    )
                    buttons.append(
                        [
                            {
                                "text": f"✕ Unsubscribe & Archive: {c['sender'][:22]}",
                                "callback_data": f"unsub:{c['email_id']}",
                            }
                        ]
                    )
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text="\n".join(lines),
                    reply_markup={"inline_keyboard": buttons},
                )
            except Exception as exc:
                logger.error("telegram_unsubscribe_failed", error=str(exc))
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=f"! Could not list newsletters: {escape_html(str(exc))}",
                )

        elif cmd == "/find":
            query = " ".join(parts[1:]).strip()
            if not query:
                await self.send_card(
                    chat_id,
                    build_info_card(
                        title="Search Usage",
                        summary="Use /find followed by keywords, e.g. /find flight ticket",
                    ),
                )
                return
            _LAST_FIND_QUERY[chat_id] = query
            status_msg = await self.telegram_client.send_message(
                chat_id=chat_id,
                text="▸ <i>Searching your encrypted emails...</i>",
            )
            msg_id = status_msg.get("message_id") if isinstance(status_msg, dict) else None
            try:
                card = await self._build_paginated_list_card(
                    user_id=user_id, list_kind="find", page=1, query=query
                )
                if msg_id:
                    with contextlib.suppress(Exception):
                        await self.telegram_client.delete_message(
                            chat_id=chat_id, message_id=int(msg_id)
                        )
                await self.send_card(chat_id, card)
            except Exception as exc:
                if msg_id:
                    with contextlib.suppress(Exception):
                        await self.telegram_client.delete_message(
                            chat_id=chat_id, message_id=int(msg_id)
                        )
                logger.error("telegram_find_failed", query=query, error=str(exc))
                await self.send_card(
                    chat_id,
                    build_error_card(
                        title="Search Failed",
                        summary=f"Could not search emails: {exc}",
                    ),
                )

        elif cmd == "/voice":
            arg = parts[1].strip().lower() if len(parts) > 1 else ""
            user = await self.user_repo.get_by_id(user_id)
            user_prefs: dict[str, Any] = dict(user.prefs) if user and user.prefs else {}

            if arg in ("on", "off"):
                enabled = arg == "on"
                user_prefs["voice_briefing"] = enabled
                await self.user_repo.update_user(user_id, UserUpdate(prefs=user_prefs))
                state_lbl = "enabled ✓" if enabled else "disabled ✕"
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=f"▸ Morning voice briefing is now <b>{state_lbl}</b> for your account.",
                )
                return

            if arg == "list":
                current_voice = resolve_voice_name(user_prefs)
                enabled = is_voice_enabled(user_prefs)
                lines = [
                    "▸ <b>Voice Briefing Settings</b>\n",
                    f"• Status: <b>{'Enabled' if enabled else 'Disabled'}</b>",
                    f"• Active Voice: <code>{escape_html(current_voice)}</code>\n",
                    "▸ <b>Available Presets:</b>",
                ]
                for key, (v_id, desc) in VOICE_PRESETS.items():
                    marker = " ✓" if v_id == current_voice else ""
                    lines.append(f"• <code>/voice {key}</code> — {desc}{marker}")
                lines.append(
                    "\n<i>Toggle with</i> <code>/voice on</code> <i>or</i> <code>/voice off</code>."
                )
                await self.telegram_client.send_message(chat_id=chat_id, text="\n".join(lines))
                return

            if arg in VOICE_PRESETS:
                v_id, desc = VOICE_PRESETS[arg]
                user_prefs["voice_name"] = arg
                await self.user_repo.update_user(user_id, UserUpdate(prefs=user_prefs))
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=f"▸ Voice updated to <b>{desc}</b> (<code>{v_id}</code>).",
                )
                return

            if arg:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "! Unknown voice option. Use <code>/voice list</code> to see available "
                        "voices, <code>/voice on|off</code>, or <code>/voice</code> to play now."
                    ),
                )
                return

            # No args: send BOTH text digest and voice briefing right now
            status_msg = await self.telegram_client.send_message(
                chat_id=chat_id,
                text="▸ <i>Preparing your text + voice briefing...</i>",
            )
            msg_id = status_msg.get("message_id") if isinstance(status_msg, dict) else None
            try:
                digest_svc = DigestService(
                    user_repo=self.user_repo,
                    email_repo=self.email_repo,
                    draft_repo=self.draft_repo,
                    telegram_repo=self.telegram_repo,
                    telegram_client=self.telegram_client,
                    auth_service=self.auth_service,
                    settings=self.settings,
                )
                await digest_svc.generate_and_dispatch_digest(
                    user_id, force=True, include_voice=True
                )
            finally:
                if msg_id:
                    with contextlib.suppress(Exception):
                        await self.telegram_client.delete_message(
                            chat_id=chat_id, message_id=int(msg_id)
                        )

        elif cmd == "/signature":
            raw_sig = command_text[len(cmd) :].strip()
            user = await self.user_repo.get_by_id(user_id)
            user_prefs = dict(user.prefs) if user and user.prefs else {}

            if not raw_sig:
                current_sig = str(user_prefs.get("signature") or "").strip()
                sig_display = (
                    f"<blockquote>{escape_html(current_sig)}</blockquote>"
                    if current_sig
                    else "<i>Not configured</i>"
                )
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "◈ <b>Email Signature</b>\n\n"
                        f"• <b>Current:</b>\n{sig_display}\n\n"
                        "▸ <b>Usage:</b>\n"
                        "• <code>/signature Best regards, Alex</code> — Set signature\n"
                        "• <code>/signature clear</code> — Remove signature"
                    ),
                )
                return

            if raw_sig.lower() in ("clear", "off", "remove", "none"):
                user_prefs["signature"] = ""
                await self.user_repo.update_user(user_id, UserUpdate(prefs=user_prefs))
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text="✓ <b>Email signature cleared.</b>",
                )
                return

            user_prefs["signature"] = raw_sig
            await self.user_repo.update_user(user_id, UserUpdate(prefs=user_prefs))
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=(
                    "✓ <b>Email Signature Updated</b>\n\n"
                    f"<blockquote>{escape_html(raw_sig)}</blockquote>\n\n"
                    "<i>This signature will be used on all future drafts and scheduled emails.</i>"
                ),
            )

        elif cmd == "/export":
            try:
                from app.core.rate_limit import rate_limit_export
                from app.services.export_service import build_user_export_csv

                await rate_limit_export(user_id)
                csv_bytes, row_count, truncated = await build_user_export_csv(
                    self.email_repo.client, user_id
                )
                if row_count == 0:
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text="▪ <b>Export</b>\n\nNo synced emails found to export yet.",
                    )
                    return
                stamp = datetime.now(UTC).strftime("%Y%m%d")
                trunc_note = " (truncated to 5 MiB)" if truncated else ""
                sent = await self.telegram_client.send_document(
                    chat_id=chat_id,
                    document_bytes=csv_bytes,
                    filename=f"email_report_{stamp}.csv",
                    caption=f"◈ <b>Email Report</b> — {row_count} email(s){trunc_note}",
                    mime_type="text/csv",
                )
                if not sent:
                    await self.telegram_client.send_message(
                        chat_id=chat_id,
                        text="! Could not upload CSV report to Telegram. Please try again.",
                    )
            except Exception as exc:
                logger.error("telegram_export_failed", error=str(exc))
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=f"! Export failed: {escape_html(str(exc))}",
                )

        elif cmd in ("/event", "/calendar", "/events"):
            await self._handle_calendar_command(
                chat_id=chat_id, user_id=user_id, cmd=cmd, arg_text=" ".join(parts[1:])
            )

        elif cmd == "/help":
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=(
                    "◈ <b>Email Agent — Command Reference</b>\n\n"
                    "<b>▸ Emails, Drafts &amp; Scheduling</b>\n"
                    "• <code>/pending</code> — Review and approve reply drafts\n"
                    "• <code>/create &lt;to&gt; &lt;notes&gt;</code> — Draft a new email "
                    "(e.g. <code>/create alex@co.com Send Q4 update</code>)\n"
                    "• <code>/schedule</code> — Guided step-by-step email scheduler "
                    "(sends automatically at scheduled time)\n"
                    "• <code>/manage</code> (or <code>/scheduled</code>) — "
                    "Edit, reschedule, or cancel scheduled emails\n"
                    "• <code>/export</code> — Download a CSV report of your emails\n\n"
                    "<b>▸ Google Calendar</b>\n"
                    "• <code>/event &lt;title&gt; | &lt;date/time&gt;</code> — "
                    "Create a calendar event with conflict check &amp; approval\n"
                    "  <i>Examples:</i> <code>/event Design Review tomorrow 3pm</code>, "
                    "<code>/event Sync | 2026-12-20 15:00</code>, or <code>/event</code>\n"
                    "• <code>/calendar</code> — View events for today &amp; next 3 days\n"
                    "• <code>/calendar today</code> / <code>/calendar tomorrow</code> "
                    "(or <code>/events</code>) — View specific day schedule\n\n"
                    "<b>▸ Inbox Intelligence</b>\n"
                    "• <code>/ask &lt;question&gt;</code> — Ask AI about your emails\n"
                    "• <code>/find &lt;keyword&gt;</code> — Search your synced emails\n"
                    "• <code>/radar</code> — Recent replies needed &amp; active follow-ups\n"
                    "• <code>/followups</code> — View open promises &amp; follow-ups\n"
                    "• <code>/urgent</code> — High-priority unread emails\n"
                    "• <code>/unsubscribe</code> — One-tap newsletter purge "
                    "(sends unsubscribe request automatically)\n\n"
                    "<b>▸ Sync, Digests &amp; Voice</b>\n"
                    "• <code>/sync</code> — Sync new emails from Gmail now\n"
                    "• <code>/digest</code> — Send your email &amp; schedule digest now\n"
                    "• <code>/voice</code> — Send text + audio briefing "
                    "(<code>/voice list</code>, <code>/voice on|off</code>)\n\n"
                    "<b>▸ Account &amp; Editing Controls</b>\n"
                    "• <code>/signature &lt;text&gt;</code> — Set or clear your email signature\n"
                    "• <code>/setkey &lt;gsk_...&gt;</code> / <code>/mykey</code> / "
                    "<code>/removekey</code> — Manage personal Groq API key\n"
                    "• <code>/snooze &lt;hours&gt;</code> / <code>/mute</code> / "
                    "<code>/settings</code> — Notification controls\n"
                    "• <code>/reconnect</code> — Re-authorize Gmail &amp; Calendar permissions\n"
                    "• <code>/disconnect</code> — Unlink this Telegram chat\n"
                    "• <code>/cancel</code> — Exit any active draft, schedule, or event edit\n\n"
                    "<i>Tip: When editing an event or draft, simply reply with your change "
                    "(e.g. a new time like 4pm, or Title: New Name), or send /cancel to stop.</i>"
                ),
            )

    # -------------------------------------------------------------------------
    # Voice Note Processing
    # -------------------------------------------------------------------------
    async def _handle_voice_note(self, chat_id: int, voice: dict[str, Any]) -> None:
        file_id = voice.get("file_id")
        if not file_id:
            return

        link = await self.telegram_repo.get_link_by_chat_id(chat_id)
        if not link:
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text="! Please link your Gmail account first by running /start.",
            )
            return

        file_meta = await self.telegram_client.get_file(file_id)
        file_path = file_meta.get("file_path") if file_meta else None
        if not file_path:
            await self.telegram_client.send_message(
                chat_id=chat_id, text="! Could not retrieve voice audio file."
            )
            return

        audio_bytes = await self.telegram_client.download_file(file_path)
        user_groq_key: str | None = None
        if self.auth_service and hasattr(self.auth_service, "get_user_groq_api_key"):
            try:
                user_groq_key = await self.auth_service.get_user_groq_api_key(link.user_id)
            except Exception:
                user_groq_key = None
        transcript = await self.groq_service.transcribe_audio(
            audio_bytes, filename="voice.ogg", api_key=user_groq_key
        )

        # Check for active pending interaction
        pending = await self.telegram_repo.get_and_clear_pending_interaction(chat_id)
        if pending and pending.type == "revision_instruction":
            esc_tr = escape_html(transcript)
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=f'▸ <i>Heard instruction:</i> "{esc_tr}"\n\nApplying revision...',
            )
            await self._apply_text_revision(
                chat_id=chat_id,
                user_id=pending.user_id,
                draft_id=pending.draft_id,
                instruction=transcript,
            )
        else:
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=f'▸ <b>Transcribed Voice Note:</b>\n\n"{escape_html(transcript)}"',
            )

    async def _apply_text_revision(
        self, chat_id: int, user_id: UUID, draft_id: UUID, instruction: str
    ) -> None:
        try:
            revised_draft, new_version = await self.approval_service.revise_draft(
                draft_id=draft_id,
                user_id=user_id,
                instruction=instruction,
            )
            email = await self.email_repo.get_by_id(revised_draft.email_id, user_id)
            if email:
                await self.notification_service.notify_new_draft(
                    draft=revised_draft,
                    version=new_version,
                    email=email,
                )
        except Exception as exc:
            logger.error("telegram_text_revision_failed", draft_id=str(draft_id), error=str(exc))
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=f"! Revision failed: {escape_html(str(exc))}",
            )

    async def _execute_custom_draft_creation(
        self,
        chat_id: int,
        user_id: UUID | str,
        recipient: str,
        instruction: str,
    ) -> None:
        """Compose a brand new outbound email draft and present it via the draft pipeline."""
        status_msg = await self.telegram_client.send_message(
            chat_id=chat_id,
            text=f"✎ <i>Composing email draft for <code>{escape_html(recipient)}</code>...</i>",
        )
        msg_id = status_msg.get("message_id") if isinstance(status_msg, dict) else None
        try:
            draft, email = await self.approval_service.create_custom_draft(
                user_id=user_id,
                recipient=recipient,
                user_instruction=instruction,
            )
            versions = await self.draft_repo.get_versions(draft.id)
            if msg_id:
                await self.telegram_client.delete_message(chat_id=chat_id, message_id=int(msg_id))

            if versions:
                await self.notification_service.notify_new_draft(
                    draft=draft,
                    version=versions[-1],
                    email=email,
                )
        except Exception as exc:
            if msg_id:
                await self.telegram_client.delete_message(chat_id=chat_id, message_id=int(msg_id))
            logger.error("execute_custom_draft_creation_failed", error=str(exc))
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=f"! Failed to compose draft: {escape_html(str(exc))}",
            )

    async def _render_updated_draft_message(
        self,
        chat_id: int,
        message_id: int,
        user_id: UUID,
        draft: Any,
        version: Any,
        email: Any,
    ) -> None:
        """Edit an existing message to display the newly revised draft."""
        now = datetime.now(UTC)
        token_expiry = now + timedelta(minutes=15)

        t_approve = secrets.token_hex(8)
        t_revise = secrets.token_hex(8)
        t_reject = secrets.token_hex(8)
        t_shorter = secrets.token_hex(8)
        t_formal = secrets.token_hex(8)
        t_friendly = secrets.token_hex(8)
        t_firm = secrets.token_hex(8)

        tokens_to_create = [
            (t_approve, "approve"),
            (t_revise, "revise"),
            (t_reject, "reject"),
            (t_shorter, "tone:shorter"),
            (t_formal, "tone:formal"),
            (t_friendly, "tone:friendly"),
            (t_firm, "tone:firm"),
        ]

        for token_val, action in tokens_to_create:
            await self.telegram_repo.create_callback_token(
                token=token_val,
                user_id=user_id,
                chat_id=chat_id,
                draft_id=draft.id,
                action=action,
                expires_at=token_expiry,
            )

        inline_rows = [
            [
                {"text": "✓ Approve & Send", "callback_data": t_approve},
                {"text": "✎ Revise", "callback_data": t_revise},
                {"text": "✕ Reject", "callback_data": t_reject},
            ],
            [
                {"text": "▪ Shorter", "callback_data": t_shorter},
                {"text": "▪ Formal", "callback_data": t_formal},
                {"text": "▪ Friendly", "callback_data": t_friendly},
                {"text": "▪ Direct", "callback_data": t_firm},
            ],
        ]

        keyboard = {"inline_keyboard": inline_rows}

        msg_text = (
            f"◈ <b>Revised Draft Ready (v{version.version})</b>\n\n"
            f"<b>From:</b> {escape_html(email.sender)}\n"
            f"<b>Subject:</b> {escape_html(email.subject)}\n\n"
            f"<b>Proposed Reply:</b>\n"
            f"<blockquote>{escape_html(version.body)}</blockquote>"
        )

        await self.telegram_client.edit_message_text(
            chat_id=chat_id,
            message_id=message_id,
            text=msg_text,
            reply_markup=keyboard,
        )

    async def _finalize_scheduled_email(
        self,
        chat_id: int,
        user_id: UUID | str,
        recipient: str,
        notes: str,
        scheduled_at: datetime,
        user_tz: str = "Asia/Kolkata",
    ) -> None:
        """Compose a preview for the scheduled email and ask user to Accept, Revise, or Cancel."""
        status_msg = await self.telegram_client.send_message(
            chat_id=chat_id,
            text="◷ <i>Composing scheduled email preview...</i>",
        )
        msg_id = status_msg.get("message_id") if isinstance(status_msg, dict) else None
        try:
            user = await self.user_repo.get_by_id(user_id)
            user_groq_key: str | None = None
            if self.auth_service and hasattr(self.auth_service, "get_user_groq_api_key"):
                with contextlib.suppress(Exception):
                    user_groq_key = await self.auth_service.get_user_groq_api_key(user_id)

            sched_svc = ScheduledEmailService(
                settings=self.settings, groq_service=self.groq_service
            )
            subject, body = await sched_svc.compose_subject_and_body(
                recipient=recipient,
                notes=notes,
                user_name=user.name if user else None,
                signature=(user.prefs or {}).get("signature") if user else None,
                api_key=user_groq_key,
            )
            if msg_id:
                with contextlib.suppress(Exception):
                    await self.telegram_client.delete_message(
                        chat_id=chat_id, message_id=int(msg_id)
                    )

            _PENDING_SCHEDULE_STATES[chat_id] = {
                "user_id": user_id,
                "stage": "review",
                "recipient": recipient,
                "notes": notes,
                "subject": subject,
                "body": body,
                "scheduled_at": scheduled_at,
                "user_tz": user_tz,
                "awaiting_revision": False,
                "created_at": time.time(),
            }
            await self._render_schedule_preview(chat_id=chat_id, message_id=None)
        except Exception as exc:
            _PENDING_SCHEDULE_STATES.pop(chat_id, None)
            if msg_id:
                with contextlib.suppress(Exception):
                    await self.telegram_client.delete_message(
                        chat_id=chat_id, message_id=int(msg_id)
                    )
            logger.error("finalize_scheduled_email_failed", error=str(exc))
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=f"✕ <b>Could not compose scheduled email:</b> {escape_html(str(exc))}",
            )

    async def _render_schedule_preview(self, chat_id: int, message_id: int | None = None) -> None:
        """Render or update the pre-schedule preview card with Accept/Revise/Cancel/Tone."""
        import zoneinfo

        state = _PENDING_SCHEDULE_STATES.get(chat_id)
        if not state:
            return
        try:
            tz = zoneinfo.ZoneInfo(state.get("user_tz", "Asia/Kolkata"))
        except Exception:
            tz = zoneinfo.ZoneInfo("Asia/Kolkata")
        local_time_str = state["scheduled_at"].astimezone(tz).strftime("%Y-%m-%d %H:%M %Z")

        text = (
            "◈ <b>Scheduled Email Preview</b>\n\n"
            f"• <b>To:</b> <code>{escape_html(state['recipient'])}</code>\n"
            f"• <b>Send At:</b> <code>{escape_html(local_time_str)}</code>\n"
            f"• <b>Subject:</b> {escape_html(state['subject'])}\n\n"
            f"<blockquote>{escape_html(state['body'])}</blockquote>"
        )
        keyboard = {
            "inline_keyboard": [
                [
                    {"text": "✓ Accept & Schedule", "callback_data": "sched_preview:accept"},
                    {"text": "✎ Revise", "callback_data": "sched_preview:revise"},
                    {"text": "✕ Cancel", "callback_data": "sched_preview:cancel"},
                ],
                [
                    {"text": "▪ Shorter", "callback_data": "sched_preview:tone:shorter"},
                    {"text": "▪ Formal", "callback_data": "sched_preview:tone:formal"},
                    {"text": "▪ Friendly", "callback_data": "sched_preview:tone:friendly"},
                    {"text": "▪ Direct", "callback_data": "sched_preview:tone:firm"},
                ],
            ]
        }
        if message_id:
            await self.telegram_client.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=text,
                reply_markup=keyboard,
            )
        else:
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=keyboard,
            )

    async def _handle_schedule_preview_callback(
        self,
        chat_id: int,
        message_id: int | None,
        user_id: UUID | str,
        action: str,
    ) -> None:
        """Handle Accept, Revise, Cancel, or Tone buttons on a scheduled email preview."""
        import zoneinfo

        state = _PENDING_SCHEDULE_STATES.get(chat_id)
        if not state or state.get("stage") != "review":
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text="› This preview has expired. Use /schedule to start a new one.",
            )
            return

        if action == "cancel":
            _PENDING_SCHEDULE_STATES.pop(chat_id, None)
            if message_id:
                await self.telegram_client.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text="✕ <b>Scheduled Email Cancelled.</b>",
                    reply_markup=None,
                )
            else:
                await self.telegram_client.send_message(
                    chat_id=chat_id, text="✕ <b>Scheduled Email Cancelled.</b>"
                )
            return

        if action == "revise":
            state["awaiting_revision"] = True
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text="✎ <b>Reply with your revision instructions</b> (or /cancel to abort):",
            )
            return

        if action.startswith("tone:"):
            tone_name = action.split(":", 1)[1]
            await self._revise_schedule_preview(
                chat_id=chat_id,
                user_id=user_id,
                tone=tone_name,
                message_id=message_id,
            )
            return

        if action == "accept":
            _PENDING_SCHEDULE_STATES.pop(chat_id, None)
            sched_svc = ScheduledEmailService(
                settings=self.settings, groq_service=self.groq_service
            )
            created = await sched_svc.create_scheduled_email(
                user_id=user_id,
                recipient=state["recipient"],
                subject=state["subject"],
                body=state["body"],
                scheduled_at=state["scheduled_at"],
            )
            try:
                tz = zoneinfo.ZoneInfo(state.get("user_tz", "Asia/Kolkata"))
            except Exception:
                tz = zoneinfo.ZoneInfo("Asia/Kolkata")
            local_time_str = state["scheduled_at"].astimezone(tz).strftime("%Y-%m-%d %H:%M %Z")

            confirm_text = (
                "✓ <b>Email Scheduled</b>\n\n"
                f"• <b>To:</b> <code>{escape_html(state['recipient'])}</code>\n"
                f"• <b>Send At:</b> <code>{escape_html(local_time_str)}</code>\n"
                f"• <b>Subject:</b> {escape_html(state['subject'])}\n\n"
                f"<blockquote>{escape_html(state['body'])}</blockquote>\n\n"
                "<i>Use /manage anytime to edit, reschedule, or cancel.</i>"
            )
            confirm_markup = {
                "inline_keyboard": [
                    [
                        {
                            "text": "✎ Edit Content",
                            "callback_data": f"sched_edit:content:{created['id']}",
                        },
                        {
                            "text": "◷ Reschedule",
                            "callback_data": f"sched_edit:time:{created['id']}",
                        },
                        {
                            "text": "✕ Cancel",
                            "callback_data": f"cancel_sched:{created['id']}",
                        },
                    ]
                ]
            }
            if message_id:
                await self.telegram_client.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text=confirm_text,
                    reply_markup=confirm_markup,
                )
            else:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=confirm_text,
                    reply_markup=confirm_markup,
                )

    async def _revise_schedule_preview(
        self,
        chat_id: int,
        user_id: UUID | str,
        instruction: str = "",
        tone: str | None = None,
        message_id: int | None = None,
    ) -> None:
        """Revise the in-flight scheduled email preview using Groq LLM."""
        state = _PENDING_SCHEDULE_STATES.get(chat_id)
        if not state:
            return
        user_groq_key: str | None = None
        if self.auth_service and hasattr(self.auth_service, "get_user_groq_api_key"):
            with contextlib.suppress(Exception):
                user_groq_key = await self.auth_service.get_user_groq_api_key(user_id)

        user = await self.user_repo.get_by_id(user_id)
        sched_svc = ScheduledEmailService(settings=self.settings, groq_service=self.groq_service)
        new_subj, new_body = await sched_svc.revise_subject_and_body(
            subject=state["subject"],
            body=state["body"],
            instruction=instruction,
            tone=tone,
            signature=(user.prefs or {}).get("signature") if user else None,
            api_key=user_groq_key,
        )
        state["subject"] = new_subj
        state["body"] = new_body
        state["created_at"] = time.time()
        await self._render_schedule_preview(chat_id=chat_id, message_id=message_id)

    async def _apply_scheduled_edit(
        self, chat_id: int, edit_state: dict[str, Any], text: str
    ) -> None:
        """Apply post-schedule edit (content, recipient, or time) to an existing scheduled email."""
        import zoneinfo

        user_id = edit_state["user_id"]
        sched_id = edit_state["scheduled_id"]
        field = edit_state["field"]
        sched_svc = ScheduledEmailService(settings=self.settings, groq_service=self.groq_service)

        if field == "recipient":
            found_email = extract_email_address(text)
            if not found_email:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text="✕ <i>Please enter a valid email address, or /cancel to abort.</i>",
                )
                return
            _PENDING_SCHEDULE_EDIT_STATES.pop(chat_id, None)
            updated = await sched_svc.update_scheduled_email(
                user_id=user_id, scheduled_id=sched_id, recipient=found_email
            )
            msg = (
                f"✓ <b>Recipient updated</b> to <code>{escape_html(found_email)}</code>."
                if updated
                else "✕ Scheduled email was not found or already sent."
            )
            await self.telegram_client.send_message(chat_id=chat_id, text=msg)
            return

        if field == "time":
            user_obj = await self.user_repo.get_by_id(user_id)
            user_tz = (
                user_obj.timezone
                if user_obj and user_obj.timezone and user_obj.timezone != "UTC"
                else "Asia/Kolkata"
            )
            parsed_dt = parse_schedule_time(text, user_timezone=user_tz)
            if not parsed_dt:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "✕ <i>Could not understand that time or it is in the past.</i>\n"
                        "Try <code>in 45m</code>, <code>21:30</code>, "
                        "<code>tomorrow 09:00</code>, or /cancel."
                    ),
                )
                return
            _PENDING_SCHEDULE_EDIT_STATES.pop(chat_id, None)
            updated = await sched_svc.update_scheduled_email(
                user_id=user_id, scheduled_id=sched_id, scheduled_at=parsed_dt
            )
            try:
                tz = zoneinfo.ZoneInfo(user_tz)
            except Exception:
                tz = zoneinfo.ZoneInfo("Asia/Kolkata")
            local_str = parsed_dt.astimezone(tz).strftime("%Y-%m-%d %H:%M %Z")
            msg = (
                f"✓ <b>Rescheduled</b> to <code>{escape_html(local_str)}</code>."
                if updated
                else "✕ Scheduled email was not found or already sent."
            )
            await self.telegram_client.send_message(chat_id=chat_id, text=msg)
            return

        if field == "content":
            _PENDING_SCHEDULE_EDIT_STATES.pop(chat_id, None)
            existing = await sched_svc.get_scheduled_email(user_id=user_id, scheduled_id=sched_id)
            if not existing or existing.get("status") != "pending":
                await self.telegram_client.send_message(
                    chat_id=chat_id, text="✕ Scheduled email was not found or already sent."
                )
                return
            user_groq_key: str | None = None
            if self.auth_service and hasattr(self.auth_service, "get_user_groq_api_key"):
                with contextlib.suppress(Exception):
                    user_groq_key = await self.auth_service.get_user_groq_api_key(user_id)
            new_subj, new_body = await sched_svc.revise_subject_and_body(
                subject=existing["subject"],
                body=existing["body"],
                instruction=text,
                api_key=user_groq_key,
            )
            updated = await sched_svc.update_scheduled_email(
                user_id=user_id,
                scheduled_id=sched_id,
                subject=new_subj,
                body=new_body,
            )
            if not updated:
                await self.telegram_client.send_message(
                    chat_id=chat_id, text="✕ Scheduled email was not found or already sent."
                )
                return
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=(
                    "✓ <b>Scheduled Email Updated</b>\n\n"
                    f"• <b>Subject:</b> {escape_html(new_subj)}\n\n"
                    f"<blockquote>{escape_html(new_body)}</blockquote>"
                ),
            )

    async def _send_scheduled_list(self, chat_id: int, user_id: UUID | str) -> None:
        """Display pending scheduled emails with Edit Content, Recipient, Time, and Cancel."""
        import zoneinfo

        try:
            user = await self.user_repo.get_by_id(user_id)
            user_tz = (
                user.timezone
                if user and user.timezone and user.timezone != "UTC"
                else "Asia/Kolkata"
            )
            try:
                tz = zoneinfo.ZoneInfo(user_tz)
            except Exception:
                tz = zoneinfo.ZoneInfo("Asia/Kolkata")

            items = await ScheduledEmailService(settings=self.settings).list_pending_for_user(
                user_id=user_id, limit=5
            )
            if not items:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "◷ <b>Manage Scheduled Emails</b>\n\n"
                        "› No pending scheduled emails.\n"
                        "<i>Use /schedule to schedule one.</i>"
                    ),
                )
                return

            for item in items:
                dt_raw = datetime.fromisoformat(str(item["scheduled_at"]).replace("Z", "+00:00"))
                dt_str = dt_raw.astimezone(tz).strftime("%d %b %H:%M %Z")
                card_text = (
                    f"◷ <b>{escape_html(item['subject'])}</b>\n"
                    f"• <b>To:</b> <code>{escape_html(item['recipient'])}</code>\n"
                    f"• <b>Send At:</b> <code>{escape_html(dt_str)}</code>\n\n"
                    f"<blockquote>{escape_html(item['body'][:400])}</blockquote>"
                )
                card_markup = {
                    "inline_keyboard": [
                        [
                            {
                                "text": "✎ Content",
                                "callback_data": f"sched_edit:content:{item['id']}",
                            },
                            {
                                "text": "✎ Recipient",
                                "callback_data": f"sched_edit:recipient:{item['id']}",
                            },
                        ],
                        [
                            {
                                "text": "◷ Reschedule",
                                "callback_data": f"sched_edit:time:{item['id']}",
                            },
                            {
                                "text": "✕ Cancel",
                                "callback_data": f"cancel_sched:{item['id']}",
                            },
                        ],
                    ]
                }
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=card_text,
                    reply_markup=card_markup,
                )
        except Exception as exc:
            logger.error("send_scheduled_list_failed", error=str(exc))
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=f"✕ <b>Could not load scheduled emails:</b> {escape_html(str(exc))}",
            )

    def _get_calendar_service(self) -> Any:
        from app.db.repos.calendar_repo import CalendarRepo
        from app.services.calendar_service import CalendarService

        auth_svc = self.auth_service or getattr(self.approval_service, "auth_service", None)
        return CalendarService(
            calendar_repo=CalendarRepo(self.email_repo.client),
            auth_service=auth_svc,
        )

    async def _handle_calendar_command(
        self, *, chat_id: int, user_id: UUID | str, cmd: str, arg_text: str
    ) -> None:
        from datetime import UTC, datetime, timedelta

        from app.services.calendar_client import CalendarPermissionError
        from app.services.calendar_service import _safe_tz, parse_google_event_times

        if cmd == "/event":
            if not arg_text.strip():
                _PENDING_CALENDAR_CREATE_STATES[chat_id] = {
                    "user_id": user_id,
                    "created_at": time.time(),
                }
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "▸ <b>Create Calendar Event</b>\n\n"
                        "Reply with the event title, date, and time:\n"
                        "• <code>Design Review tomorrow 3pm</code>\n"
                        "• <code>Project Discussion | 2026-12-20 15:00</code>\n"
                        "• <code>Team Sync | 22 Dec 4pm-5pm</code>\n\n"
                        "<i>Send /cancel to abort.</i>"
                    ),
                )
                return
            await self._propose_manual_calendar_event(
                chat_id=chat_id, user_id=user_id, raw_text=arg_text
            )
            return

        # /calendar [today | tomorrow] or /events
        scope = arg_text.strip().lower()
        try:
            u_row = await self.user_repo.get_by_id(user_id)
            tz_name = (u_row.timezone if u_row else None) or "Asia/Kolkata"
            tz = _safe_tz(tz_name)
            local_now = datetime.now(UTC).astimezone(tz)
            day_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)

            if scope == "today":
                w_start, w_end = day_start, day_start + timedelta(days=1)
                heading = "▸ <b>Today's Calendar</b>"
            elif scope == "tomorrow":
                w_start, w_end = day_start + timedelta(days=1), day_start + timedelta(days=2)
                heading = "▸ <b>Tomorrow's Calendar</b>"
            else:
                w_start, w_end = day_start, day_start + timedelta(days=4)
                heading = "▸ <b>Upcoming Calendar (Next 3 Days)</b>"

            cal_svc = self._get_calendar_service()
            events = await cal_svc.get_events_for_range(
                user_id, w_start.astimezone(UTC), w_end.astimezone(UTC)
            )
            if not events:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=f"{heading}\n\nNo events scheduled for this period.",
                )
                return

            lines = [heading + "\n"]
            for ev in events[:15]:
                s_dt, e_dt = parse_google_event_times(ev, tz_name)
                if s_dt and e_dt:
                    s_loc = s_dt.astimezone(tz)
                    e_loc = e_dt.astimezone(tz)
                    when = (
                        f"{s_loc.strftime('%a %d %b')} · "
                        f"{s_loc.strftime('%I:%M %p').lstrip('0')} – "
                        f"{e_loc.strftime('%I:%M %p').lstrip('0')}"
                    )
                else:
                    when = "All day"
                title = escape_html(str(ev.get("summary") or "Untitled Event"))
                loc = str(ev.get("location") or "").strip()
                lines.append(f"• <b>{title}</b>\n  {escape_html(when)}")
                if loc:
                    lines.append(f"  Location: {escape_html(loc)}")
            await self.telegram_client.send_message(chat_id=chat_id, text="\n".join(lines))
        except CalendarPermissionError:
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=(
                    "! Google Calendar permission is not granted yet.\n"
                    "Run /reconnect to authorize Calendar access."
                ),
            )
        except Exception as exc:
            logger.error("telegram_calendar_list_failed", error=str(exc))
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=f"! Could not load calendar: {escape_html(str(exc))}",
            )

    async def _propose_manual_calendar_event(
        self, *, chat_id: int, user_id: UUID | str, raw_text: str
    ) -> None:
        from app.models.db import CalendarEventStatus
        from app.services.calendar_service import (
            build_calendar_approval_markup,
            format_calendar_approval_card,
            parse_event_input,
        )

        try:
            u_row = await self.user_repo.get_by_id(user_id)
            tz_name = (u_row.timezone if u_row else None) or "Asia/Kolkata"
            title, start_utc, end_utc = parse_event_input(raw_text, user_timezone=tz_name)
            cal_svc = self._get_calendar_service()
            conflict_summary = await cal_svc.check_conflicts(
                user_id, start_utc, end_utc, tz_name=tz_name
            )
            ev = await cal_svc.calendar_repo.create_event_record(
                user_id=user_id,
                title=title,
                start_at=start_utc,
                end_at=end_utc,
                timezone_str=tz_name,
                conflict_summary=conflict_summary,
                status=CalendarEventStatus.PENDING_APPROVAL,
            )
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=format_calendar_approval_card(ev, tz_name=tz_name),
                reply_markup=build_calendar_approval_markup(ev.id),
            )
        except Exception as exc:
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=f"! Could not parse event: {escape_html(str(exc))}",
            )

    async def _apply_calendar_event_edit(
        self, *, chat_id: int, user_id: UUID | str, event_id: str, raw_text: str
    ) -> None:
        from app.models.db import CalendarEventStatus
        from app.services.calendar_service import (
            build_calendar_approval_markup,
            format_calendar_approval_card,
            parse_event_input,
        )

        try:
            u_row = await self.user_repo.get_by_id(user_id)
            tz_name = (u_row.timezone if u_row else None) or "Asia/Kolkata"
            cal_svc = self._get_calendar_service()
            existing_ev = await cal_svc.calendar_repo.get_event_by_id(event_id, user_id)
            dur_mins = 60
            if existing_ev:
                dur_mins = max(
                    15,
                    int((existing_ev.end_at - existing_ev.start_at).total_seconds() // 60),
                )
            title, start_utc, end_utc = parse_event_input(
                raw_text,
                user_timezone=tz_name,
                default_title=existing_ev.title if existing_ev else None,
                default_start_at=existing_ev.start_at if existing_ev else None,
                default_duration_mins=dur_mins,
            )
            conflict_summary = await cal_svc.check_conflicts(
                user_id, start_utc, end_utc, tz_name=tz_name
            )
            updated = await cal_svc.calendar_repo.update_event_record(
                event_id,
                user_id,
                {
                    "title": title,
                    "start_at": start_utc.isoformat(),
                    "end_at": end_utc.isoformat(),
                    "conflict_summary": conflict_summary,
                    "status": CalendarEventStatus.PENDING_APPROVAL.value,
                },
            )
            if updated:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=format_calendar_approval_card(updated, tz_name=tz_name),
                    reply_markup=build_calendar_approval_markup(updated.id),
                )
        except Exception as exc:
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=f"! Could not update event: {escape_html(str(exc))}",
            )

    async def _handle_calendar_callback(
        self, *, chat_id: int, message_id: int | None, user_id: UUID | str, token: str
    ) -> None:
        from app.models.db import CalendarEventStatus
        from app.services.calendar_client import CalendarPermissionError

        action, target_id = token.split(":", 1)
        cal_svc = self._get_calendar_service()

        if action == "cal_approve":
            try:
                from app.services.calendar_service import _safe_tz

                created = await cal_svc.approve_and_create_event(target_id, user_id)
                tz = _safe_tz(created.timezone)
                s_loc = created.start_at.astimezone(tz)
                e_loc = created.end_at.astimezone(tz)
                when_str = (
                    f"{s_loc.strftime('%a, %d %b %Y')} · "
                    f"{s_loc.strftime('%I:%M %p').lstrip('0')} – "
                    f"{e_loc.strftime('%I:%M %p').lstrip('0')} ({tz.key})"
                )
                loc_line = (
                    f"\n<b>Location:</b> {escape_html(created.location)}"
                    if created.location
                    else ""
                )
                link_line = (
                    f'\n\n<a href="{escape_html(created.html_link)}">Open in Google Calendar</a>'
                    if created.html_link
                    else ""
                )
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        f"✓ <b>Added to Google Calendar</b>\n\n"
                        f"<b>Title:</b> {escape_html(created.title)}\n"
                        f"<b>When:</b> {escape_html(when_str)}"
                        f"{loc_line}{link_line}"
                    ),
                )
            except CalendarPermissionError:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=(
                        "! Google Calendar permission is missing. "
                        "Run /reconnect to grant Calendar access, then tap Add again."
                    ),
                )
            except Exception as exc:
                await self.telegram_client.send_message(
                    chat_id=chat_id,
                    text=f"! Could not create calendar event: {escape_html(str(exc))}",
                )
            return

        if action == "cal_edit":
            _PENDING_CALENDAR_EDIT_STATES[chat_id] = {
                "user_id": user_id,
                "event_id": target_id,
                "created_at": time.time(),
            }
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text=(
                    "✎ <b>Edit Event Details</b>\n\n"
                    "Reply with what you want to change (unchanged fields are kept):\n"
                    "• <code>4pm</code> or <code>4pm-5:30pm</code>\n"
                    "• <code>tomorrow 11am</code> or <code>22 Dec 3pm</code>\n"
                    "• <code>Sync with Alex | 2026-12-20 16:00</code>\n\n"
                    "<i>Send /cancel to abort.</i>"
                ),
            )
            return

        if action == "cal_skip":
            await cal_svc.calendar_repo.update_event_record(
                target_id, user_id, {"status": CalendarEventStatus.SKIPPED.value}
            )
            if message_id:
                await self.telegram_client.edit_message_text(
                    chat_id=chat_id,
                    message_id=message_id,
                    text="✕ <b>Calendar event skipped.</b>",
                )
            else:
                await self.telegram_client.send_message(
                    chat_id=chat_id, text="✕ <b>Calendar event skipped.</b>"
                )
            return

        if action in ("cal_brief", "cal_emails"):
            await self.telegram_client.send_message(
                chat_id=chat_id,
                text="◈ Use /find or /digest to view related emails and context for this meeting.",
            )
