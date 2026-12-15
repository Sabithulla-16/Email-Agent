"""Deterministic Telegram HTML + InlineKeyboardMarkup renderer for TelegramCard."""

from __future__ import annotations

from typing import Any

from app.models.telegram_card import CardButton, CardItem, CardPriority, CardType, TelegramCard
from app.services.card_sanitizer import clip_text
from app.services.telegram_client import MAX_MESSAGE_LENGTH, escape_html

ITEMS_PER_PAGE = 5
_SAFE_HTML_BUDGET = MAX_MESSAGE_LENGTH - 120  # Reserve margin for HTML entities/tags

_TYPE_ICON: dict[CardType, str] = {
    "new_email": "▸",
    "urgent": "!",
    "summary": "◈",
    "draft_reply": "✎",
    "confirmation": "✓",
    "error": "!",
    "info": "▪",
    "answer": "◈",
    "reminder": "◷",
}

_PRIORITY_BADGE: dict[CardPriority, str] = {
    "high": "High",
    "medium": "Medium",
    "low": "Low",
}


def _format_item_html(idx: int, item: CardItem) -> str:
    sender = escape_html(clip_text(item.sender, 60)) if item.sender else "Unknown"
    subject = escape_html(clip_text(item.subject, 90)) if item.subject else "(No subject)"
    lines = [f"{idx}. <b>{sender}</b> — {subject}"]
    if item.snippet:
        lines.append(f"   <i>{escape_html(clip_text(item.snippet, 120))}</i>")
    if item.meta:
        lines.append(f"   <code>{escape_html(clip_text(item.meta, 60))}</code>")
    return "\n".join(lines)


def _build_inline_keyboard(card: TelegramCard) -> dict[str, Any] | None:
    rows: list[list[dict[str, Any]]] = []
    for row in card.buttons[:3]:
        tg_row: list[dict[str, Any]] = []
        for btn in row[:2]:
            label = clip_text(btn.text, 24)
            btn_dict: dict[str, Any] = {"text": label}
            if btn.url:
                btn_dict["url"] = btn.url
            elif btn.callback:
                btn_dict["callback_data"] = btn.callback[:64]
            else:
                continue
            tg_row.append(btn_dict)
        if tg_row:
            rows.append(tg_row)

    return {"inline_keyboard": rows} if rows else None


def render_card(card: TelegramCard) -> tuple[str, dict[str, Any] | None]:
    """Render a TelegramCard into safe Telegram HTML and optional InlineKeyboardMarkup.

    All plain-text fields are clipped to character budgets *before* HTML escaping
    so tags and entities (e.g. &amp;) can never be split across a truncation boundary.
    """
    icon = _TYPE_ICON.get(card.type, "▪")
    title = escape_html(clip_text(card.title, 60))
    parts: list[str] = [f"{icon} <b>{title}</b>"]

    if card.type in ("urgent", "new_email", "reminder") and card.priority == "high":
        parts.append(f"<i>Priority: {_PRIORITY_BADGE[card.priority]}</i>")

    meta_lines: list[str] = []
    if card.sender:
        meta_lines.append(f"<b>From:</b> {escape_html(clip_text(card.sender, 120))}")
    if card.subject:
        meta_lines.append(f"<b>Subject:</b> {escape_html(clip_text(card.subject, 160))}")
    if card.time:
        meta_lines.append(f"<b>Time:</b> {escape_html(clip_text(card.time, 60))}")
    if meta_lines:
        parts.append("\n".join(meta_lines))

    if card.summary:
        parts.append(escape_html(clip_text(card.summary, 280)))

    if card.body:
        parts.append(escape_html(clip_text(card.body, 1500)))

    if card.fields:
        field_lines = [
            f"<b>{escape_html(clip_text(f.label, 48))}:</b> "
            f"{escape_html(clip_text(f.value, 200))}"
            for f in card.fields[:6]
        ]
        parts.append("\n".join(field_lines))

    if card.draft:
        draft_budget = min(1800, max(300, _SAFE_HTML_BUDGET - sum(len(p) for p in parts) - 64))
        safe_draft = escape_html(clip_text(card.draft, draft_budget))
        parts.append(f"<blockquote>{safe_draft}</blockquote>")

    # Render all items, dropping whole trailing items only if HTML exceeds Telegram's 4096 limit
    if card.items:
        base_len = sum(len(p) + 2 for p in parts)
        item_blocks: list[str] = []
        omitted = 0
        for offset, item in enumerate(card.items):
            block = _format_item_html(offset + 1, item)
            if base_len + sum(len(b) + 2 for b in item_blocks) + len(block) > _SAFE_HTML_BUDGET:
                omitted = len(card.items) - offset
                break
            item_blocks.append(block)
        if item_blocks:
            parts.append("\n\n".join(item_blocks))
        if omitted > 0:
            parts.append(f"<i>…and {omitted} more item(s) omitted to fit message size.</i>")

    html_text = "\n\n".join(parts)
    if len(html_text) > MAX_MESSAGE_LENGTH:
        # Emergency plain-text clip on body/summary already keeps us under 4096,
        # but guard against extreme HTML entity expansion.
        html_text = html_text[: MAX_MESSAGE_LENGTH - 1]
        last_lt = html_text.rfind("<")
        last_gt = html_text.rfind(">")
        if last_lt > last_gt:
            html_text = html_text[:last_lt]

    keyboard = _build_inline_keyboard(card)
    return html_text, keyboard


def paginate_items(
    items: list[CardItem],
    page: int = 1,
    per_page: int = ITEMS_PER_PAGE,
) -> tuple[list[CardItem], int, int]:
    """Slice items for the requested 1-based page, returning (slice, clamped_page, total_pages)."""
    if not items:
        return [], 1, 1
    total_pages = max(1, (len(items) + per_page - 1) // per_page)
    clamped = max(1, min(page, total_pages))
    start = (clamped - 1) * per_page
    return items[start : start + per_page], clamped, total_pages


def make_button(
    text: str,
    *,
    callback: str = "",
    url: str = "",
    style: str = "primary",
) -> CardButton:
    """Create a CardButton with safe label clipping."""
    return CardButton(
        text=clip_text(text, 24),
        callback=callback[:64],
        url=url,
        style=style if style in ("primary", "success", "danger") else "primary",  # type: ignore[arg-type]
    )
