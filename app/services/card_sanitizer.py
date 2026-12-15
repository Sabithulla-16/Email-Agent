"""Targeted plain-text sanitizer and budget clipper for Telegram cards."""

from __future__ import annotations

import re

_FENCE_RE = re.compile(r"```(?:[a-zA-Z0-9_+-]*\n)?(.*?)```", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_BOLD_STAR_RE = re.compile(r"\*\*([^\n*]+?)\*\*")
_BOLD_UNDER_RE = re.compile(r"__([^\n_]+?)__")
_HEADING_RE = re.compile(r"(?m)^#{1,6}\s+")
_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>\n]*>")
_EMAIL_REF_RE = re.compile(r"\s*(?:\[Email\s*#\d+\]|【Email\s*#\d+】)", re.IGNORECASE)
_MULTI_BLANK_RE = re.compile(r"\n{3,}")


def sanitize_llm_text(text: str) -> str:
    """Strip markdown structural patterns and HTML tags from LLM-generated text.

    Preserves real content containing single '*', '_', or '#' (e.g., Invoice_2024,
    C#, #4521). Never call this on untrusted sender/subject metadata.
    """
    if not text:
        return ""
    cleaned = text.strip()
    cleaned = _FENCE_RE.sub(r"\1", cleaned)
    cleaned = _INLINE_CODE_RE.sub(r"\1", cleaned)
    cleaned = _BOLD_STAR_RE.sub(r"\1", cleaned)
    cleaned = _BOLD_UNDER_RE.sub(r"\1", cleaned)
    cleaned = _HEADING_RE.sub("", cleaned)
    cleaned = _HTML_TAG_RE.sub("", cleaned)
    cleaned = _EMAIL_REF_RE.sub("", cleaned)
    cleaned = _MULTI_BLANK_RE.sub("\n\n", cleaned)
    return cleaned.strip()


def clip_text(text: str, max_len: int) -> str:
    """Clip plain text to max_len characters, appending '…' if truncated."""
    if max_len <= 0:
        return ""
    if len(text) <= max_len:
        return text
    if max_len == 1:
        return "…"
    return text[: max_len - 1].rstrip() + "…"
