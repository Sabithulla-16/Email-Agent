"""Tests for structured Telegram cards, sanitizer, renderer, pagination, and response engine."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from app.models.telegram_card import (
    CardField,
    CardItem,
    LLMCardPayload,
    decode_uuid_b62,
    encode_uuid_b62,
)
from app.services.card_renderer import render_card
from app.services.card_sanitizer import clip_text, sanitize_llm_text
from app.services.response_engine import (
    build_answer_card,
    build_confirmation_card,
    build_draft_reply_card,
    build_error_card,
    build_info_card,
    build_new_email_card,
    build_reminder_card,
    build_summary_card,
    build_urgent_card,
    generate_llm_card_payload,
)
from app.services.telegram_service import TelegramService


def test_base62_uuid_round_trip() -> None:
    uid = uuid4()
    encoded = encode_uuid_b62(uid)
    assert len(encoded) == 22
    assert decode_uuid_b62(encoded) == uid


def test_sanitizer_preserves_real_symbols_and_strips_markdown() -> None:
    raw = (
        "## Invoice_2024\n**Urgent**: C# ticket #4521 for `user_1` "
        "【Email #14】【Email #42】 [Email #7] ```py\nx = 1\n``` <b>hi</b>"
    )
    cleaned = sanitize_llm_text(raw)
    assert "Invoice_2024" in cleaned
    assert "C#" in cleaned
    assert "#4521" in cleaned
    assert "user_1" in cleaned
    assert "Email #14" not in cleaned
    assert "Email #42" not in cleaned
    assert "Email #7" not in cleaned
    assert "**" not in cleaned
    assert "```" not in cleaned
    assert "<b>" not in cleaned
    assert "## " not in cleaned


def test_card_item_auto_clips_long_snippet_without_crashing() -> None:
    item = CardItem(
        id="id1",
        sender="S" * 150,
        subject="Sub" * 80,
        snippet="The Training & Placement cell invites proposals. " * 10,
    )
    assert len(item.sender) == 120
    assert len(item.subject) == 160
    assert len(item.snippet) == 200
    assert item.snippet.endswith("…")


def test_sanitizer_converts_markdown_tables_to_clean_bullets() -> None:
    raw = (
        "Here are the emails:\n\n"
        "| # | Date & Time | Subject | Summary |\n"
        "|---|-------------|---------|---------|\n"
        "| 14 | 2026-12-14 13:48 | Re: Team VIKRAM | Extended deadline. |\n"
        "| 42 | 2026-12-11 05:54 | Team VIKRAM | Recruitment open. |\n"
    )
    cleaned = sanitize_llm_text(raw)
    assert "|---" not in cleaned
    assert "|" not in cleaned
    assert "• 2026-12-14 13:48 — Re: Team VIKRAM — Extended deadline." in cleaned
    assert "• 2026-12-11 05:54 — Team VIKRAM — Recruitment open." in cleaned


def test_digest_open_inbox_button_opens_gmail_url() -> None:
    card = build_summary_card(title="Morning Digest", items=[])
    _, markup = render_card(card)
    assert markup is not None
    first_btn = markup["inline_keyboard"][0][0]
    assert first_btn["text"] == "Open Inbox"
    assert first_btn["url"] == "https://mail.google.com/mail/u/0/#inbox"


def test_clip_text_appends_ellipsis() -> None:
    assert clip_text("hello", 10) == "hello"
    clipped = clip_text("A" * 70, 60)
    assert len(clipped) == 60
    assert clipped.endswith("…")


def test_render_all_nine_card_types_and_escape_html() -> None:
    eid = uuid4()
    did = uuid4()
    cards = [
        build_new_email_card(
            email_id=eid,
            sender="Alice <alice@acme.co> & Co",
            subject="C# Invoice_2024 #4521",
            summary="Please review <script>alert(1)</script>.",
        ),
        build_urgent_card(
            email_id=eid,
            sender="Boss",
            subject="Deadline today",
            summary="Sign off by 5 PM.",
        ),
        build_reminder_card(
            email_id=eid,
            sender="Snoozed Sender",
            subject="Follow up on contract",
            summary="Reminder triggered.",
        ),
        build_draft_reply_card(
            draft_id=did,
            sender="Alice",
            subject="Re: Contract",
            summary="Draft ready",
            draft_body="Hi Alice, sounds good & approved!",
        ),
        build_confirmation_card(title="Sent", summary="Email sent.", undo_cb="undo:1"),
        build_error_card(title="Sync Error", summary="Timed out.", retry_cb="retry:1"),
        build_info_card(title="Help", summary="Use /digest or /pending."),
        build_answer_card(
            title="Inbox Answer",
            body="B" * 1600,
            fields=[CardField(label="Source 1", value="Flight Confirmation")],
        ),
        build_summary_card(
            title="Daily Digest",
            items=[
                CardItem(
                    id=encode_uuid_b62(uuid4()),
                    sender=f"Sender {i}",
                    subject=f"Subject {i}",
                    snippet=f"Summary {i}",
                )
                for i in range(7)
            ],
            page=1,
            list_kind="digest",
        ),
    ]

    for card in cards:
        html_text, markup = render_card(card)
        assert len(html_text) <= 4096
        assert "<script>" not in html_text
        if markup:
            rows = markup["inline_keyboard"]
            assert len(rows) <= 3
            for row in rows:
                assert len(row) <= 2
                for btn in row:
                    assert len(btn["text"]) <= 24
                    if "callback_data" in btn:
                        assert len(btn["callback_data"].encode("utf-8")) <= 64


def test_summary_card_shows_all_items_without_pagination_or_emojis() -> None:
    items = [
        CardItem(id=f"item{i}", sender=f"S{i}", subject=f"Sub{i}", snippet=f"Body{i}")
        for i in range(12)
    ]
    card = build_summary_card(
        title="Urgent Emails",
        items=items,
        list_kind="urgent",
        show_actions=False,
    )
    text, markup = render_card(card)
    assert "12. <b>S11</b>" in text
    assert "(1/" not in text
    assert markup is None
    for forbidden in ("🔴", "🟡", "🟢", "◀", "▶", "🔔", "📩", "🚨", "📋", "✅", "⚠️"):
        assert forbidden not in text


def test_pre_render_truncation_never_splits_html_entities() -> None:
    card = build_answer_card(
        title="Q&A",
        body="&" * 1600,
    )
    html_text, _ = render_card(card)
    assert len(html_text) <= 4096
    # Every '&' in plain text must be properly escaped as '&amp;'
    assert not html_text.endswith("&")
    assert not html_text.endswith("&am")


@pytest.mark.asyncio
async def test_response_engine_isolates_llm_and_falls_back_on_error() -> None:
    groq = MagicMock()
    groq.chat_completion_with_fallback = AsyncMock(
        return_value=(
            '{"title": "**Invoice_2024**", "summary": "Summary here", '
            '"fields": [{"label": "Ref", "value": "#4521"}], "draft": "Hi!"}',
            "llama",
        )
    )
    payload = await generate_llm_card_payload(groq, "Summarize")
    assert isinstance(payload, LLMCardPayload)
    assert payload.title == "Invoice_2024"
    assert payload.fields[0].value == "#4521"

    # Malformed JSON triggers deterministic fallback
    groq.chat_completion_with_fallback = AsyncMock(return_value=("not json", "llama"))
    fallback = await generate_llm_card_payload(
        groq, "Summarize", fallback_title="Fallback", fallback_summary="Safe **text**"
    )
    assert fallback.title == "Fallback"
    assert fallback.summary == "Safe text"


@pytest.mark.asyncio
async def test_telegram_service_pagination_and_reminder_card() -> None:
    user_id = uuid4()
    chat_id = 123456
    emails = [
        SimpleNamespace(
            id=uuid4(),
            user_id=user_id,
            sender=f"Sender {i}",
            sender_email=f"s{i}@example.com",
            subject=f"Urgent Matter {i}",
            snippet=f"Snippet {i}",
            body_clean=f"Body {i}",
            labels=["important"],
            received_at=datetime.now(UTC),
        )
        for i in range(7)
    ]

    tg_client = MagicMock()
    tg_client.send_message = AsyncMock(return_value={"message_id": 10})
    tg_client.edit_message_text = AsyncMock(return_value={"message_id": 10})
    tg_client.answer_callback_query = AsyncMock(return_value=True)

    tg_repo = MagicMock()
    tg_repo.get_link_by_chat_id = AsyncMock(
        return_value=SimpleNamespace(user_id=user_id, chat_id=chat_id, is_active=True)
    )

    email_repo = MagicMock()
    email_repo.list_by_user = AsyncMock(return_value=emails)
    email_repo.get_by_id = AsyncMock(return_value=emails[0])

    svc = TelegramService(
        user_repo=MagicMock(upsert_notification_prefs=AsyncMock()),
        email_repo=email_repo,
        draft_repo=MagicMock(),
        telegram_repo=tg_repo,
        approval_service=MagicMock(),
        notification_service=MagicMock(),
        telegram_client=tg_client,
    )

    # 1. Reminder card (◷ monochrome icon + Snooze & Open buttons, no emojis)
    await svc.send_reminder_for_email(chat_id, emails[0], summary_text="Follow up now.")
    rem_kwargs = tg_client.send_message.call_args.kwargs
    assert "◷" in rem_kwargs["text"]
    assert "🔔" not in rem_kwargs["text"]
    btns = rem_kwargs["reply_markup"]["inline_keyboard"][0]
    assert [b["text"] for b in btns] == ["Snooze", "Open"]

    # 2. Inline callback action open_inbox sends a fresh card without crashing
    await svc._handle_callback_query(
        {
            "id": "cb1",
            "data": f"open_inbox:{encode_uuid_b62(user_id)}",
            "message": {"chat": {"id": chat_id}, "message_id": 99},
        }
    )
    inbox_kwargs = tg_client.send_message.call_args.kwargs
    assert "7. <b>Sender 6</b>" in inbox_kwargs["text"]
    tg_client.answer_callback_query.assert_awaited()
