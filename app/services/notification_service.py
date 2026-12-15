"""Notification delivery service supporting Telegram, quiet hours, snooze, and minimal mode."""

import secrets
import zoneinfo
from datetime import UTC, datetime, time, timedelta
from typing import Any

import structlog

from app.core.config import Settings, get_settings
from app.db.repos.draft_repo import DraftRepo
from app.db.repos.email_repo import EmailRepo
from app.db.repos.telegram_repo import TelegramRepo
from app.db.repos.user_repo import UserRepo
from app.models.db import (
    DraftRow,
    DraftVersionRow,
    EmailAnalysisRow,
    EmailPriority,
    EmailRow,
    NotificationPrefsRow,
    UserRow,
)
from app.models.telegram_card import CardButton, CardField, TelegramCard
from app.services.approval_service import resolve_reply_recipient
from app.services.card_renderer import make_button, render_card
from app.services.card_sanitizer import clip_text
from app.services.extra_extractors import ExtraExtractorsService
from app.services.smart_actions import SmartActionsService
from app.services.telegram_client import TelegramClient

logger = structlog.get_logger("app.services.notification")


class NotificationService:
    """Manages notification dispatch across channels with quiet-hours and snooze enforcement."""

    def __init__(
        self,
        user_repo: UserRepo,
        email_repo: EmailRepo,
        draft_repo: DraftRepo,
        telegram_repo: TelegramRepo,
        telegram_client: TelegramClient | None = None,
        settings: Settings | None = None,
    ) -> None:
        self.user_repo = user_repo
        self.email_repo = email_repo
        self.draft_repo = draft_repo
        self.telegram_repo = telegram_repo
        self.settings = settings or get_settings()
        self.telegram_client = telegram_client or TelegramClient(
            telegram_repo=telegram_repo, settings=self.settings
        )

    def is_in_quiet_hours(
        self,
        quiet_start: time | None,
        quiet_end: time | None,
        user_timezone: str = "Asia/Kolkata",
    ) -> bool:
        """Evaluate if current wall-clock time in user timezone falls into quiet hours."""
        if not quiet_start or not quiet_end:
            return False

        tz: Any
        try:
            effective_tz = (
                user_timezone if user_timezone and user_timezone != "UTC" else "Asia/Kolkata"
            )
            tz = zoneinfo.ZoneInfo(effective_tz)
        except Exception:
            tz = zoneinfo.ZoneInfo("Asia/Kolkata")

        now_local = datetime.now(tz).time()

        if quiet_start <= quiet_end:
            return quiet_start <= now_local <= quiet_end
        else:
            # Over midnight (e.g. 22:00 to 07:00)
            return now_local >= quiet_start or now_local <= quiet_end

    async def should_suppress_notification(
        self,
        user: UserRow,
        prefs: NotificationPrefsRow | None,
        priority: EmailPriority = EmailPriority.MEDIUM,
    ) -> bool:
        """Check snooze timestamp and quiet hours."""
        now = datetime.now(UTC)

        if prefs:
            # 1. Snooze check
            if prefs.snoozed_until and prefs.snoozed_until > now:
                logger.info("notification_suppressed_by_snooze", user_id=str(user.id))
                return True

            # 2. Quiet hours check (high priority bypasses quiet hours)
            if (
                priority != EmailPriority.HIGH
                and prefs.quiet_start
                and prefs.quiet_end
                and self.is_in_quiet_hours(prefs.quiet_start, prefs.quiet_end, user.timezone)
            ):
                logger.info("notification_suppressed_by_quiet_hours", user_id=str(user.id))
                return True

        return False

    async def notify_new_draft(
        self,
        draft: DraftRow,
        version: DraftVersionRow,
        email: EmailRow,
        analysis: EmailAnalysisRow | None = None,
    ) -> dict[str, Any]:
        """Format and dispatch new draft notification to user's configured channel."""
        user = await self.user_repo.get_by_id(draft.user_id)
        if not user:
            return {"status": "skipped", "reason": "user_not_found"}

        prefs = await self.user_repo.get_notification_prefs(user.id)
        priority = analysis.priority if analysis else EmailPriority.MEDIUM

        if await self.should_suppress_notification(user, prefs, priority):
            return {"status": "suppressed", "reason": "quiet_or_snoozed"}

        # Channel selection: default to Telegram if linked, otherwise web
        telegram_link = await self.telegram_repo.get_link_by_user_id(user.id)
        channel = prefs.channel if prefs else "telegram"

        if channel == "none":
            return {"status": "skipped", "reason": "notifications_disabled"}

        if channel == "telegram" and telegram_link and telegram_link.is_active:
            return await self._dispatch_telegram_draft_notification(
                chat_id=telegram_link.chat_id,
                user=user,
                draft=draft,
                version=version,
                email=email,
                analysis=analysis,
            )

        # Web / push notification fallback (stored in database / logged)
        logger.info(
            "notification_queued_for_web",
            user_id=str(user.id),
            draft_id=str(draft.id),
        )
        return {"status": "delivered_web", "channel": "web"}

    async def _dispatch_telegram_draft_notification(
        self,
        chat_id: int,
        user: UserRow,
        draft: DraftRow,
        version: DraftVersionRow,
        email: EmailRow,
        analysis: EmailAnalysisRow | None,
    ) -> dict[str, Any]:
        """Generate single-use callback tokens and send inline keyboard message via Telegram."""
        now = datetime.now(UTC)
        token_expiry = now + timedelta(minutes=15)

        # Single-use opaque tokens (16 hex chars each, <= 64 bytes total callback_data)
        t_approve = secrets.token_hex(8)
        t_revise = secrets.token_hex(8)
        t_reject = secrets.token_hex(8)
        t_shorter = secrets.token_hex(8)
        t_formal = secrets.token_hex(8)
        t_friendly = secrets.token_hex(8)
        t_firm = secrets.token_hex(8)

        # Store single-use tokens in callback_tokens table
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
                user_id=user.id,
                chat_id=chat_id,
                draft_id=draft.id,
                action=action,
                expires_at=token_expiry,
            )

        to_addr, reply_to_mismatch, ignored_reply_to = resolve_reply_recipient(email)
        approve_label = f"✓ Approve & Send to {to_addr}"
        if len(approve_label) > 24:
            # Keep recipient visible in the card field while fitting 24-char button limit
            approve_label = f"✓ Send {to_addr}"[:24]

        # Build structured fields (bill, security alert, reply-to mismatch, notes/summary)
        extra_svc = ExtraExtractorsService()
        fields: list[CardField] = [
            CardField(label="To", value=clip_text(to_addr, 200)),
        ]
        bill = extra_svc.extract_bill(email)
        if bill:
            fields.append(
                CardField(
                    label="Bill",
                    value=f"{bill['currency']} {bill['amount']:.2f} (Due: {bill['due_date']})",
                )
            )
        phishing = extra_svc.scan_phishing_indicators(email)
        if phishing:
            fields.append(
                CardField(
                    label="Security Alert",
                    value="Suspicious links / phishing indicators detected!",
                )
            )
        if reply_to_mismatch and ignored_reply_to:
            fields.append(
                CardField(
                    label="Reply-To Mismatch",
                    value=f"Ignored off-domain {ignored_reply_to}; sending to {to_addr}.",
                )
            )

        is_composed = "COMPOSED" in (email.labels or [])
        summary_text = (
            email.body_clean[:200]
            if is_composed
            else (analysis.summary if analysis else (email.snippet or ""))
        )
        priority_val: Any = (
            analysis.priority.value
            if analysis and hasattr(analysis.priority, "value")
            else (str(analysis.priority) if analysis else "medium")
        )
        if priority_val not in ("high", "medium", "low"):
            priority_val = "medium"

        button_rows: list[list[CardButton]] = [
            [
                make_button(approve_label, callback=t_approve, style="success"),
                make_button("✎ Revise", callback=t_revise, style="primary"),
            ],
            [
                make_button("Regenerate", callback=t_shorter, style="primary"),
                make_button("✕ Reject", callback=t_reject, style="danger"),
            ],
        ]
        url_row: list[CardButton] = []
        meeting_info = SmartActionsService().extract_meeting_details(email)
        if meeting_info and meeting_info.get("calendar_url"):
            url_row.append(
                make_button("◷ Calendar", url=meeting_info["calendar_url"], style="primary")
            )
        frontend_url = self.settings.FRONTEND_BASE_URL.rstrip("/")
        if frontend_url and not ("localhost" in frontend_url or "127.0.0.1" in frontend_url):
            url_row.append(
                make_button(
                    "⟡ Web App", url=f"{frontend_url}/drafts/{draft.id}", style="primary"
                )
            )
        if url_row:
            button_rows.append(url_row[:2])

        card = TelegramCard(
            type="draft_reply",
            priority=priority_val,
            title=(
                f"Composed Draft (v{version.version})"
                if is_composed
                else f"New Draft Ready (v{version.version})"
            ),
            sender="" if is_composed else clip_text(email.sender, 160),
            subject=clip_text(email.subject, 200),
            summary=clip_text(summary_text, 280),
            fields=fields[:6],
            draft=clip_text(version.body, 1800),
            buttons=button_rows[:3],
        )
        msg_text, keyboard = render_card(card)

        sent_msg = await self.telegram_client.send_message(
            chat_id=chat_id,
            text=msg_text,
            reply_markup=keyboard,
        )

        return {
            "status": "delivered_telegram",
            "chat_id": chat_id,
            "message_id": sent_msg.get("message_id") if sent_msg else None,
        }
