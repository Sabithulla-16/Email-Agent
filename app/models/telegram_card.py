"""Structured Telegram card models and stateless base62 UUID helpers."""

from __future__ import annotations

import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

CardType = Literal[
    "new_email",
    "urgent",
    "summary",
    "draft_reply",
    "confirmation",
    "error",
    "info",
    "answer",
    "reminder",
]
CardPriority = Literal["high", "medium", "low"]
ButtonStyle = Literal["primary", "success", "danger"]

_BASE62_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
_CALLBACK_PATTERN = re.compile(r"^[A-Za-z0-9_:-]+$")


def encode_uuid_b62(value: UUID | str) -> str:
    """Encode a UUID into a compact 22-character base62 string."""
    uid = value if isinstance(value, UUID) else UUID(str(value))
    num = uid.int
    chars: list[str] = []
    for _ in range(22):
        num, rem = divmod(num, 62)
        chars.append(_BASE62_ALPHABET[rem])
    return "".join(reversed(chars))


def decode_uuid_b62(encoded: str) -> UUID:
    """Decode a 22-character base62 string back into a UUID."""
    if len(encoded) != 22:
        raise ValueError("Invalid base62 UUID length")
    num = 0
    for ch in encoded:
        idx = _BASE62_ALPHABET.find(ch)
        if idx == -1:
            raise ValueError(f"Invalid base62 character: {ch!r}")
        num = num * 62 + idx
    return UUID(int=num)


class CardField(BaseModel):
    """Single key-value metadata field on a Telegram card."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(..., min_length=1, max_length=48)
    value: str = Field(..., min_length=1, max_length=200)


class CardItem(BaseModel):
    """Typed list item for paginated digests, pending drafts, and search results."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(..., min_length=1, max_length=40)
    sender: str = Field(default="", max_length=120)
    subject: str = Field(default="", max_length=160)
    snippet: str = Field(default="", max_length=200)
    priority: CardPriority = "medium"
    meta: str = Field(default="", max_length=80)


class CardButton(BaseModel):
    """Inline keyboard button definition."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=24)
    callback: str = Field(default="", max_length=64)
    url: str = Field(default="", max_length=512)
    style: ButtonStyle = "primary"

    @field_validator("callback")
    @classmethod
    def _validate_callback(cls, val: str) -> str:
        if not val:
            return val
        if len(val.encode("utf-8")) > 64:
            raise ValueError("callback_data exceeds 64 bytes")
        if not _CALLBACK_PATTERN.match(val):
            raise ValueError("callback_data must match action:id format")
        return val


class LLMCardPayload(BaseModel):
    """Strict subset of card fields that the LLM is allowed to generate."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="", max_length=120)
    summary: str = Field(default="", max_length=400)
    fields: list[CardField] = Field(default_factory=list, max_length=6)
    draft: str = Field(default="", max_length=2000)


class TelegramCard(BaseModel):
    """Canonical structured Telegram card rendered into HTML + InlineKeyboardMarkup."""

    model_config = ConfigDict(extra="forbid")

    type: CardType
    priority: CardPriority = "medium"
    title: str = Field(..., min_length=1, max_length=60)
    sender: str = Field(default="", max_length=160)
    subject: str = Field(default="", max_length=200)
    time: str = Field(default="", max_length=80)
    summary: str = Field(default="", max_length=280)
    body: str = Field(default="", max_length=1500)
    fields: list[CardField] = Field(default_factory=list, max_length=6)
    items: list[CardItem] = Field(default_factory=list)
    draft: str = Field(default="", max_length=1800)
    page: int = Field(default=1, ge=1)
    total_pages: int = Field(default=1, ge=1)
    list_kind: str = Field(default="", max_length=24)
    buttons: list[list[CardButton]] = Field(default_factory=list, max_length=3)

    @field_validator("buttons")
    @classmethod
    def _validate_button_grid(cls, rows: list[list[CardButton]]) -> list[list[CardButton]]:
        if len(rows) > 3:
            raise ValueError("Maximum 3 button rows allowed")
        for row in rows:
            if len(row) > 2:
                raise ValueError("Maximum 2 buttons per row allowed")
        return rows
