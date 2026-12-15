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
_TABLE_SEP_RE = re.compile(r"^\s*\|?(?:\s*:?-{2,}:?\s*\|)+\s*$")
_MULTI_BLANK_RE = re.compile(r"\n{3,}")


def _convert_markdown_tables(text: str) -> str:
    """Convert Markdown pipe tables into clean plain-text bullet lines."""
    lines = text.splitlines()
    out: list[str] = []
    headers: list[str] = []
    in_table = False

    for line in lines:
        stripped = line.strip()
        if "|" in stripped and (stripped.startswith("|") or stripped.count("|") >= 2):
            if _TABLE_SEP_RE.match(stripped):
                in_table = True
                continue
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if not in_table and not headers:
                headers = cells
                continue
            # Data row: drop bare '#' / numeric-only index first column if present
            if headers and headers[0] in ("#", "No", "No.", "ID") and len(cells) == len(headers):
                cells = cells[1:]
            non_empty = [c for c in cells if c]
            if non_empty:
                out.append("• " + " — ".join(non_empty))
            in_table = True
        else:
            if in_table and headers and len(out) == 0:
                out.append(" • ".join(h for h in headers if h))
            headers = []
            in_table = False
            out.append(line)

    return "\n".join(out)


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
    cleaned = _convert_markdown_tables(cleaned)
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
