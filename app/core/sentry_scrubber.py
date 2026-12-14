"""PII and secret scrubbing for Sentry events before transmission."""

import re
from typing import Any, cast

from sentry_sdk.types import Event, Hint

_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_GROQ_KEY_RE = re.compile(r"gsk_[A-Za-z0-9]{10,}")
_GOOGLE_TOKEN_RE = re.compile(r"(ya29\.|1//)[A-Za-z0-9\-._~+/]+")
_SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "cookie",
        "set-cookie",
        "x-telegram-bot-api-secret-token",
        "x-csrf-token",
        "password",
        "token",
        "access_token",
        "refresh_token",
        "id_token",
        "api_key",
        "groq_api_key",
        "body",
        "body_text",
        "body_html",
        "raw_payload",
        "email_body",
    }
)


def scrub_text(value: str) -> str:
    """Redact emails, bearer tokens, Groq keys, and Google OAuth tokens from text."""
    text = _EMAIL_RE.sub("[REDACTED_EMAIL]", value)
    text = _BEARER_RE.sub(r"\1[REDACTED_TOKEN]", text)
    text = _GROQ_KEY_RE.sub("[REDACTED_GROQ_KEY]", text)
    text = _GOOGLE_TOKEN_RE.sub("[REDACTED_GOOGLE_TOKEN]", text)
    return text


def _scrub_obj(obj: Any, depth: int = 0) -> Any:
    if depth > 8:
        return obj
    if isinstance(obj, str):
        return scrub_text(obj)
    if isinstance(obj, list):
        return [_scrub_obj(item, depth + 1) for item in obj]
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            key_lower = str(k).lower()
            if key_lower in _SENSITIVE_KEYS:
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = _scrub_obj(v, depth + 1)
        return cleaned
    return obj


def sentry_before_send(event: Event, _hint: Hint) -> Event | None:
    """Strip PII, email bodies, tokens, and auth headers from Sentry events."""
    ev = cast(dict[str, Any], event)
    ev.pop("user", None)
    if "request" in ev and isinstance(ev["request"], dict):
        req = ev["request"]
        req.pop("cookies", None)
        req.pop("data", None)
        if isinstance(req.get("headers"), dict):
            req["headers"] = _scrub_obj(req["headers"])
        if isinstance(req.get("query_string"), str):
            req["query_string"] = scrub_text(req["query_string"])

    if "extra" in ev:
        ev["extra"] = _scrub_obj(ev["extra"])
    if "breadcrumbs" in ev:
        ev["breadcrumbs"] = _scrub_obj(ev["breadcrumbs"])
    if "exception" in ev:
        ev["exception"] = _scrub_obj(ev["exception"])
    if isinstance(ev.get("message"), str):
        ev["message"] = scrub_text(ev["message"])

    return event
