"""Follow-up and commitment tracking service."""

import re
from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID

import structlog

from app.core.vault import get_token_vault
from app.db.client import get_supabase

logger = structlog.get_logger("app.services.followup")

COMMITMENT_PATTERNS = [
    r"\bi will\s+([a-zA-Z\s]{5,50}?)(?:\s+by|\s+tomorrow|\s+next|\.|\,)",
    r"\bi'll\s+([a-zA-Z\s]{5,50}?)(?:\s+by|\s+tomorrow|\s+next|\.|\,)",
    r"\bi promise to\s+([a-zA-Z\s]{5,50}?)(?:\s+by|\s+tomorrow|\.|\,)",
]


class FollowupService:
    """Detects and tracks pending follow-ups and outgoing user commitments."""

    def __init__(self, client: Any = None) -> None:
        self._client = client

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = get_supabase()
        return self._client

    def detect_commitments(self, text: str) -> list[str]:
        """Extract explicit user promises and commitments from sent messages."""
        commitments: list[str] = []
        for pat in COMMITMENT_PATTERNS:
            matches = re.finditer(pat, text, re.IGNORECASE)
            for m in matches:
                clause = m.group(1).strip()
                if clause and len(clause) > 5:
                    commitments.append(f"Promise: {clause}")
        return commitments

    async def register_commitment(
        self,
        user_id: UUID | str,
        email_id: UUID | str | None,
        promise_text: str,
        days_due: int = 3,
    ) -> dict[str, Any] | None:
        """Store tracked commitment in database."""
        now = datetime.now(UTC)
        deadline = (now + timedelta(days=days_due)).date()

        vault = get_token_vault()
        payload = {
            "user_id": str(user_id),
            "email_id": str(email_id) if email_id else None,
            "promise": vault.encrypt_field(promise_text),
            "promised_to": vault.encrypt_field("Recipient"),
            "due_date": deadline.isoformat(),
            "status": "open",
            "created_at": now.isoformat(),
        }
        try:
            res = await self.client.table("commitments").insert(payload).execute()
            if res.data:
                row = dict(cast(dict[str, Any], res.data[0]))
                row["promise"] = vault.decrypt_field(row.get("promise"))
                row["promised_to"] = vault.decrypt_field(row.get("promised_to"))
                return row
            return None
        except Exception as exc:
            logger.debug("register_commitment_failed", error=str(exc))
            return None

    async def list_open_commitments(self, user_id: UUID | str) -> list[dict[str, Any]]:
        """List open commitments for a user."""
        vault = get_token_vault()
        try:
            res = await (
                self.client.table("commitments")
                .select("id,user_id,email_id,promise,promised_to,due_date,status,created_at")
                .eq("user_id", str(user_id))
                .eq("status", "open")
                .order("created_at", desc=True)
                .execute()
            )
            rows = []
            for item in res.data or []:
                row = dict(cast(dict[str, Any], item))
                row["promise"] = vault.decrypt_field(row.get("promise"))
                row["promised_to"] = vault.decrypt_field(row.get("promised_to"))
                rows.append(row)
            return rows
        except Exception as exc:
            logger.debug("list_commitments_failed", error=str(exc))
            return []

    async def list_open_followups(
        self,
        user_id: UUID | str,
        limit: int = 25,
        max_inactive_days: int = 3,
    ) -> list[dict[str, Any]]:
        """List open follow-ups, hiding those inactive > max_inactive_days unless due in future."""
        vault = get_token_vault()
        now = datetime.now(UTC)
        cutoff = now - timedelta(days=max_inactive_days)
        try:
            res = await (
                self.client.table("followups")
                .select(
                    "id,user_id,email_id,recipient,subject,sent_at,due_at,"
                    "resolved,status,created_at"
                )
                .eq("user_id", str(user_id))
                .eq("resolved", False)
                .order("due_at", desc=False)
                .limit(limit)
                .execute()
            )
            rows = []
            for item in res.data or []:
                row = dict(cast(dict[str, Any], item))
                if row.get("status") in ("resolved", "expired"):
                    continue
                sent_raw = row.get("sent_at") or row.get("created_at")
                due_raw = row.get("due_at")
                sent_dt = _parse_utc_dt(sent_raw)
                due_dt = _parse_utc_dt(due_raw)
                if sent_dt is not None and sent_dt < cutoff and (due_dt is None or due_dt <= now):
                    continue
                row["subject"] = vault.decrypt_field(row.get("subject")) or "Follow-up"
                row["recipient"] = vault.decrypt_field(row.get("recipient")) or ""
                rows.append(row)
            return rows
        except Exception as exc:
            logger.debug("list_open_followups_failed", error=str(exc))
            return []

    async def register_followup(
        self,
        user_id: UUID | str,
        email_id: UUID | str | None,
        recipient: str,
        subject: str,
        days_due: int = 3,
    ) -> dict[str, Any] | None:
        """Track a sent email in followups so /radar and /followups can nudge if no reply."""
        now = datetime.now(UTC)
        due_at = now + timedelta(days=days_due)
        vault = get_token_vault()
        payload = {
            "user_id": str(user_id),
            "email_id": str(email_id) if email_id else None,
            "recipient": vault.encrypt_field(recipient),
            "subject": vault.encrypt_field(subject or "Follow-up"),
            "sent_at": now.isoformat(),
            "due_at": due_at.isoformat(),
            "resolved": False,
            "created_at": now.isoformat(),
        }
        try:
            res = await self.client.table("followups").insert(payload).execute()
            if res.data:
                return dict(cast(dict[str, Any], res.data[0]))
            return None
        except Exception as exc:
            logger.debug("register_followup_failed", error=str(exc))
            return None

    async def get_radar_summary(
        self,
        user_id: UUID | str,
        email_repo: Any | None = None,
        draft_repo: Any | None = None,
        limit: int = 5,
        max_age_days: int = 3,
    ) -> dict[str, list[dict[str, Any]]]:
        """Compile 'People waiting on you' and 'People you are waiting on' for user_id."""
        waiting_on_you: list[dict[str, Any]] = []
        waiting_on_others: list[dict[str, Any]] = []
        now = datetime.now(UTC)
        age_cutoff = now - timedelta(days=max_age_days)

        if email_repo is not None:
            try:
                recent_emails = await email_repo.list_by_user(user_id=user_id, limit=25)
                for em in recent_emails:
                    received_dt = _parse_utc_dt(getattr(em, "received_at", None))
                    if received_dt is not None and received_dt < age_cutoff:
                        continue
                    analysis = await email_repo.get_analysis(em.id)
                    if analysis and analysis.needs_reply:
                        # Exclude emails that already have a sent reply draft
                        if draft_repo is not None and hasattr(draft_repo, "get_by_email_id"):
                            try:
                                existing_draft = await draft_repo.get_by_email_id(em.id, user_id)
                                if (
                                    existing_draft
                                    and str(
                                        getattr(
                                            existing_draft.status, "value", existing_draft.status
                                        )
                                    )
                                    == "sent"
                                ):
                                    continue
                            except Exception:
                                pass
                        waiting_on_you.append(
                            {
                                "email_id": str(em.id),
                                "sender": em.sender,
                                "subject": em.subject,
                                "priority": str(analysis.priority),
                                "summary": analysis.summary,
                            }
                        )
                        if len(waiting_on_you) >= limit:
                            break
            except Exception as exc:
                logger.debug("radar_waiting_on_you_failed", error=str(exc))

        # Commitments stay open until completed/cancelled/genuine due_date passes
        today = now.date()
        commitments = await self.list_open_commitments(user_id)
        for c in commitments:
            due_raw = str(c.get("due_date") or "").strip()
            if due_raw:
                try:
                    if datetime.fromisoformat(due_raw).date() < today:
                        continue
                except ValueError:
                    pass
            waiting_on_others.append(
                {
                    "type": "commitment",
                    "id": str(c.get("id", "")),
                    "email_id": str(c.get("email_id") or ""),
                    "label": c.get("promise", ""),
                    "target": c.get("promised_to", "Recipient"),
                    "due_date": due_raw or "Pending",
                }
            )
            if len(waiting_on_others) >= limit:
                break

        followups = await self.list_open_followups(
            user_id, limit=limit, max_inactive_days=max_age_days
        )
        for row in followups:
            waiting_on_others.append(
                {
                    "type": "followup",
                    "id": str(row.get("id", "")),
                    "email_id": str(row.get("email_id") or ""),
                    "label": row.get("subject", "Follow-up"),
                    "target": row.get("recipient", ""),
                    "due_date": str(row.get("due_at") or "Pending")[:10],
                }
            )

        return {
            "waiting_on_you": waiting_on_you[:limit],
            "waiting_on_others": waiting_on_others[:limit],
        }


def _parse_utc_dt(value: Any) -> datetime | None:
    """Parse datetime or ISO string into timezone-aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if isinstance(value, str) and value.strip():
        try:
            dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
        except ValueError:
            return None
    return None
