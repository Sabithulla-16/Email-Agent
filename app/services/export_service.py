"""Lightweight CSV report export service with formula-injection protection."""

from __future__ import annotations

import csv
import io
from typing import Any, cast
from uuid import UUID

from app.db.repos.email_repo import EmailRepo
from app.services.audit_service import record_audit_safe

MAX_EXPORT_BYTES = 5 * 1024 * 1024  # 5 MiB egress cap
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_cell(value: Any) -> str:
    """Neutralize CSV formula injection in spreadsheet tools (Excel/Sheets)."""
    text = "" if value is None else str(value)
    if text and text[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


async def build_user_export_csv(
    client: Any,
    user_id: UUID | str,
    *,
    limit: int = 500,
    max_bytes: int = MAX_EXPORT_BYTES,
) -> tuple[bytes, int, bool]:
    """Build a UTF-8-BOM CSV report of the user's emails.

    Returns (csv_bytes, row_count, truncated).
    """
    uid = str(user_id)
    email_repo = EmailRepo(client)

    emails_res = (
        await client.table("emails")
        .select("id,sender,sender_email,subject,snippet,received_at,labels")
        .eq("user_id", uid)
        .order("received_at", desc=True)
        .limit(limit)
        .execute()
    )
    raw_emails = cast(list[dict[str, Any]], emails_res.data or [])
    decrypted = [email_repo.decrypt_email_dict(row) for row in raw_emails]

    def _render(rows: list[dict[str, Any]]) -> bytes:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["received_at", "sender", "sender_email", "subject", "labels", "snippet"])
        for em in rows:
            labels = em.get("labels") or []
            labels_str = ", ".join(str(x) for x in labels) if isinstance(labels, list) else ""
            writer.writerow(
                [
                    _safe_csv_cell(em.get("received_at", "")),
                    _safe_csv_cell(em.get("sender", "")),
                    _safe_csv_cell(em.get("sender_email", "")),
                    _safe_csv_cell(em.get("subject", "")),
                    _safe_csv_cell(labels_str),
                    _safe_csv_cell(em.get("snippet", "")),
                ]
            )
        # UTF-8 with BOM so Excel/Sheets open Unicode cleanly
        return buf.getvalue().encode("utf-8-sig")

    truncated = False
    csv_bytes = _render(decrypted)
    while len(csv_bytes) > max_bytes and decrypted:
        decrypted.pop()
        truncated = True
        csv_bytes = _render(decrypted)

    await record_audit_safe(
        client=client,
        action="data_exported",
        entity="account",
        entity_id=uid,
        user_id=uid,
        meta={"format": "csv", "emails_count": len(decrypted), "truncated": truncated},
    )
    return csv_bytes, len(decrypted), truncated
