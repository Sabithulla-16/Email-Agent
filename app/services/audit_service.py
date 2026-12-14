"""Non-blocking, PII-free audit logging service."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import sentry_sdk
import structlog

from supabase import AsyncClient

logger = structlog.get_logger("app.services.audit")

_DISALLOWED_META_KEYS = frozenset(
    {
        "subject",
        "body",
        "body_text",
        "body_html",
        "body_clean",
        "email",
        "sender_email",
        "to",
        "from",
        "token",
        "access_token",
        "refresh_token",
    }
)


def sanitize_audit_meta(meta: dict[str, Any] | None) -> dict[str, Any]:
    """Strip any disallowed PII/content fields from audit metadata."""
    if not meta:
        return {}
    return {k: v for k, v in meta.items() if str(k).lower() not in _DISALLOWED_META_KEYS}


async def record_audit_safe(
    client: AsyncClient,
    action: str,
    entity: str,
    entity_id: str | None = None,
    user_id: UUID | str | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    """Write a PII-free audit row; log to Sentry and continue on failure."""
    payload = {
        "action": action,
        "entity": entity,
        "entity_id": str(entity_id) if entity_id is not None else None,
        "user_id": str(user_id) if user_id is not None else None,
        "meta": sanitize_audit_meta(meta),
        "ts": datetime.now(UTC).isoformat(),
    }
    try:
        await client.table("audit_log").insert(payload).execute()
    except Exception as exc:
        logger.error("audit_log_write_failed", action=action, entity=entity, error=str(exc))
        sentry_sdk.capture_exception(exc)
