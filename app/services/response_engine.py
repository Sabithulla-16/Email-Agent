"""Structured Telegram response engine and deterministic card builders."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import structlog

from app.models.telegram_card import (
    CardButton,
    CardField,
    CardItem,
    CardPriority,
    LLMCardPayload,
    TelegramCard,
    encode_uuid_b62,
)
from app.services.card_renderer import ITEMS_PER_PAGE, make_button, paginate_items
from app.services.card_sanitizer import clip_text, sanitize_llm_text

logger = structlog.get_logger("app.services.response_engine")

_LLM_SYSTEM_PROMPT = """You are the content engine of a Telegram email assistant.
Output ONE valid JSON object with ONLY these 4 keys and nothing else:
{
  "title": "short plain-text title, max 60 chars",
  "summary": "concise plain-text summary, max 280 chars",
  "fields": [{"label": "string", "value": "plain text max 200 chars"}],
  "draft": "plain-text reply draft if applicable, else empty string"
}

HARD RULES:
- Output raw JSON only. No markdown, no code fences, no HTML.
- Plain text inside all values. Never invent senders, dates, or facts.
- Never include buttons, type, priority, sender, subject, or time keys."""


def sanitize_llm_payload(raw: LLMCardPayload) -> LLMCardPayload:
    """Sanitize and clip only LLM-generated fields."""
    clean_fields = [
        CardField(
            label=clip_text(sanitize_llm_text(f.label), 48) or "Info",
            value=clip_text(sanitize_llm_text(f.value), 200) or "-",
        )
        for f in raw.fields[:6]
        if f.label.strip() and f.value.strip()
    ]
    return LLMCardPayload(
        title=clip_text(sanitize_llm_text(raw.title), 60),
        summary=clip_text(sanitize_llm_text(raw.summary), 280),
        fields=clean_fields,
        draft=clip_text(sanitize_llm_text(raw.draft), 1800),
    )


async def generate_llm_card_payload(
    groq_service: Any,
    user_prompt: str,
    *,
    api_key: str | None = None,
    fallback_title: str = "Email Update",
    fallback_summary: str = "",
    fallback_draft: str = "",
) -> LLMCardPayload:
    """Ask Groq for structured LLMCardPayload JSON; fall back deterministically on error."""
    try:
        raw_text, _ = await groq_service.chat_completion_with_fallback(
            messages=[
                {"role": "system", "content": _LLM_SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
            max_tokens=600,
            response_format={"type": "json_object"},
            api_key=api_key,
        )
        parsed = json.loads(raw_text)
        payload = LLMCardPayload.model_validate(parsed)
        return sanitize_llm_payload(payload)
    except Exception as exc:
        logger.warning("response_engine_llm_fallback", error=str(exc))
        return LLMCardPayload(
            title=clip_text(fallback_title, 60),
            summary=clip_text(sanitize_llm_text(fallback_summary), 280),
            fields=[],
            draft=clip_text(sanitize_llm_text(fallback_draft), 1800),
        )


def build_new_email_card(
    *,
    email_id: UUID | str,
    sender: str,
    subject: str,
    time_str: str = "",
    summary: str = "",
    priority: CardPriority = "medium",
    fields: list[CardField] | None = None,
    title: str = "New Email",
) -> TelegramCard:
    """Build a new_email card with fixed code-owned action buttons."""
    b62 = encode_uuid_b62(email_id)
    return TelegramCard(
        type="new_email",
        priority=priority,
        title=clip_text(title, 60),
        sender=clip_text(sender, 160),
        subject=clip_text(subject, 200),
        time=clip_text(time_str, 80),
        summary=clip_text(summary, 280),
        fields=(fields or [])[:6],
        buttons=[
            [
                make_button("Reply", callback=f"reply:{b62}", style="primary"),
                make_button("Summarize", callback=f"summarize:{b62}", style="primary"),
            ],
            [
                make_button("Archive", callback=f"archive:{b62}", style="primary"),
                make_button("Delete", callback=f"delete:{b62}", style="danger"),
            ],
        ],
    )


def build_urgent_card(
    *,
    email_id: UUID | str,
    sender: str,
    subject: str,
    time_str: str = "",
    summary: str = "",
    fields: list[CardField] | None = None,
    title: str = "Urgent Email",
) -> TelegramCard:
    """Build an urgent card with fixed Reply Now, Snooze, and Open buttons."""
    b62 = encode_uuid_b62(email_id)
    return TelegramCard(
        type="urgent",
        priority="high",
        title=clip_text(title, 60),
        sender=clip_text(sender, 160),
        subject=clip_text(subject, 200),
        time=clip_text(time_str, 80),
        summary=clip_text(summary, 280),
        fields=(fields or [])[:6],
        buttons=[
            [
                make_button("Reply Now", callback=f"reply_now:{b62}", style="primary"),
                make_button("Snooze", callback=f"snooze:{b62}", style="primary"),
            ],
            [
                make_button("Open", callback=f"open:{b62}", style="primary"),
            ],
        ],
    )


def build_reminder_card(
    *,
    email_id: UUID | str,
    sender: str,
    subject: str,
    time_str: str = "",
    summary: str = "",
    fields: list[CardField] | None = None,
    title: str = "Email Reminder",
) -> TelegramCard:
    """Build a snoozed/follow-up reminder card with Snooze and Open buttons."""
    b62 = encode_uuid_b62(email_id)
    return TelegramCard(
        type="reminder",
        priority="high",
        title=clip_text(title, 60),
        sender=clip_text(sender, 160),
        subject=clip_text(subject, 200),
        time=clip_text(time_str, 80),
        summary=clip_text(summary, 280),
        fields=(fields or [])[:6],
        buttons=[
            [
                make_button("Snooze", callback=f"snooze:{b62}", style="primary"),
                make_button("Open", callback=f"open:{b62}", style="primary"),
            ],
        ],
    )


def build_draft_reply_card(
    *,
    draft_id: UUID | str,
    sender: str,
    subject: str,
    summary: str,
    draft_body: str,
    priority: CardPriority = "medium",
    time_str: str = "",
    fields: list[CardField] | None = None,
    title: str = "Draft Reply Ready",
    send_cb: str | None = None,
    edit_cb: str | None = None,
    regen_cb: str | None = None,
    discard_cb: str | None = None,
    extra_url_buttons: list[CardButton] | None = None,
) -> TelegramCard:
    """Build a draft_reply card with Send, Edit, Regenerate, Discard buttons."""
    b62 = encode_uuid_b62(draft_id)
    rows: list[list[CardButton]] = [
        [
            make_button("Send", callback=send_cb or f"send:{b62}", style="success"),
            make_button("Edit", callback=edit_cb or f"edit:{b62}", style="primary"),
        ],
        [
            make_button("Regenerate", callback=regen_cb or f"regenerate:{b62}", style="primary"),
            make_button("Discard", callback=discard_cb or f"discard:{b62}", style="danger"),
        ],
    ]
    if extra_url_buttons:
        rows.append(extra_url_buttons[:2])

    return TelegramCard(
        type="draft_reply",
        priority=priority,
        title=clip_text(title, 60),
        sender=clip_text(sender, 160),
        subject=clip_text(subject, 200),
        time=clip_text(time_str, 80),
        summary=clip_text(summary, 280),
        fields=(fields or [])[:6],
        draft=clip_text(draft_body, 1800),
        buttons=rows[:3],
    )


def build_summary_card(
    *,
    title: str,
    summary: str = "",
    items: list[CardItem] | None = None,
    fields: list[CardField] | None = None,
    page: int = 1,
    list_kind: str = "",
    inbox_id: str = "inbox",
    show_actions: bool = True,
    extra_buttons: list[list[CardButton]] | None = None,
) -> TelegramCard:
    """Build a paginated summary card (5 items/page) for digests and inbox lists."""
    all_items = items or []
    sliced, clamped_page, total_pages = paginate_items(
        all_items, page=page, per_page=ITEMS_PER_PAGE
    )

    rows: list[list[CardButton]] = []
    if extra_buttons:
        rows.extend(extra_buttons[:2])
    elif show_actions:
        rows.append(
            [
                make_button("Open Inbox", callback=f"open_inbox:{inbox_id}", style="primary"),
                make_button("Mark All Read", callback=f"mark_all_read:{inbox_id}", style="success"),
            ]
        )

    return TelegramCard(
        type="summary",
        priority="medium",
        title=clip_text(title, 60),
        summary=clip_text(summary, 280),
        fields=(fields or [])[:6],
        items=sliced,
        page=clamped_page,
        total_pages=total_pages,
        list_kind=list_kind[:24],
        buttons=rows[:2] if total_pages > 1 and list_kind else rows[:3],
    )


def build_confirmation_card(
    *,
    title: str,
    summary: str,
    fields: list[CardField] | None = None,
    undo_cb: str = "",
    view_cb: str = "",
) -> TelegramCard:
    """Build a confirmation card with optional Undo and View buttons."""
    row: list[CardButton] = []
    if undo_cb:
        row.append(make_button("Undo", callback=undo_cb, style="danger"))
    if view_cb:
        row.append(make_button("View", callback=view_cb, style="primary"))
    return TelegramCard(
        type="confirmation",
        priority="low",
        title=clip_text(title, 60),
        summary=clip_text(summary, 280),
        fields=(fields or [])[:6],
        buttons=[row] if row else [],
    )


def build_error_card(
    *,
    title: str,
    summary: str,
    retry_cb: str = "",
    fields: list[CardField] | None = None,
) -> TelegramCard:
    """Build an error card with an optional Retry button."""
    buttons = [[make_button("Retry", callback=retry_cb, style="primary")]] if retry_cb else []
    return TelegramCard(
        type="error",
        priority="high",
        title=clip_text(title, 60),
        summary=clip_text(summary, 280),
        fields=(fields or [])[:6],
        buttons=buttons,
    )


def build_info_card(
    *,
    title: str,
    summary: str = "",
    body: str = "",
    fields: list[CardField] | None = None,
    buttons: list[list[CardButton]] | None = None,
) -> TelegramCard:
    """Build a neutral info card for help, settings, and status responses."""
    return TelegramCard(
        type="info",
        priority="low",
        title=clip_text(title, 60),
        summary=clip_text(summary, 280),
        body=clip_text(body, 1500),
        fields=(fields or [])[:6],
        buttons=(buttons or [])[:3],
    )


def build_answer_card(
    *,
    title: str,
    body: str,
    fields: list[CardField] | None = None,
    buttons: list[list[CardButton]] | None = None,
) -> TelegramCard:
    """Build a conversational answer card (body up to 1500 chars) for /ask & Inbox Q&A."""
    return TelegramCard(
        type="answer",
        priority="low",
        title=clip_text(title, 60),
        body=clip_text(sanitize_llm_text(body), 1500),
        fields=(fields or [])[:6],
        buttons=(buttons or [])[:3],
    )
