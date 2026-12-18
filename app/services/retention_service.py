"""Automated Data Retention and Privacy Pruning Service."""

from datetime import UTC, datetime, timedelta
from typing import Any

import structlog

from app.core.vault import TokenVault, get_token_vault
from app.db.client import get_supabase
from app.services.audit_service import record_audit_safe

logger = structlog.get_logger("app.services.retention")


class RetentionService:
    """Enforces 30-day email body retention and prunes expired sessions and tokens."""

    def __init__(self, client: Any | None = None, vault: TokenVault | None = None) -> None:
        self._client = client
        self._vault = vault

    @property
    def vault(self) -> TokenVault:
        if self._vault is None:
            self._vault = get_token_vault()
        return self._vault

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = get_supabase()
        return self._client

    @client.setter
    def client(self, val: object) -> None:
        self._client = val

    async def prune_old_email_bodies(self, retention_days: int = 30) -> int:
        """Encrypt-prune email bodies, snippets, and embeddings older than retention_days.

        Skips emails that still have active/pending drafts so pending AI or approval
        workflows are not corrupted. Raises on DB failure so ARQ can retry.
        """
        cutoff = (datetime.now(UTC) - timedelta(days=retention_days)).isoformat()
        encrypted_marker = self.vault.encrypt_field("[RETENTION_PRUNED]")

        # Identify email_ids with active drafts to protect them from premature pruning
        protected_email_ids: set[str] = set()
        try:
            active_drafts = await (
                self.client.table("drafts")
                .select("email_id")
                .in_(
                    "status",
                    ["draft_generated", "pending_approval", "revising", "approved", "sending"],
                )
                .execute()
            )
            for row in active_drafts.data or []:
                if row.get("email_id"):
                    protected_email_ids.add(str(row["email_id"]))
        except Exception as exc:
            logger.warning("retention_active_draft_lookup_failed", error=str(exc))

        update_payload: dict[str, Any] = {
            "body_clean": encrypted_marker,
            "snippet": encrypted_marker,
            "embedding": None,
            "pruned": True,
        }

        query = (
            self.client.table("emails")
            .update(update_payload)
            .lt("received_at", cutoff)
            .eq("pruned", False)
        )
        if protected_email_ids:
            # PostgREST `not.in.(...)` filter
            ids_csv = ",".join(sorted(protected_email_ids)[:200])
            query = query.not_.in_("id", f"({ids_csv})")

        res = await query.execute()
        count = len(res.data) if res.data else 0
        logger.info(
            "retention_pruned_email_bodies",
            count=count,
            cutoff=cutoff,
            protected_count=len(protected_email_ids),
        )
        return count

    async def prune_expired_tokens_and_sessions(self) -> dict[str, int]:
        """Purge expired temporary tokens, interactions, and revoked/expired sessions."""
        now_iso = datetime.now(UTC).isoformat()
        pruned_stats = {
            "sessions": 0,
            "revoked_sessions": 0,
            "link_tokens": 0,
            "callback_tokens": 0,
            "pending_interactions": 0,
        }

        res = await self.client.table("sessions").delete().lt("expires_at", now_iso).execute()
        pruned_stats["sessions"] = len(res.data) if res.data else 0

        res_rev = await self.client.table("sessions").delete().lt("revoked_at", now_iso).execute()
        pruned_stats["revoked_sessions"] = len(res_rev.data) if res_rev.data else 0

        res_link = (
            await self.client.table("telegram_link_tokens")
            .delete()
            .lt("expires_at", now_iso)
            .execute()
        )
        pruned_stats["link_tokens"] = len(res_link.data) if res_link.data else 0

        res_cb = (
            await self.client.table("callback_tokens").delete().lt("expires_at", now_iso).execute()
        )
        pruned_stats["callback_tokens"] = len(res_cb.data) if res_cb.data else 0

        try:
            res_pi = (
                await self.client.table("pending_interactions")
                .delete()
                .lt("expires_at", now_iso)
                .execute()
            )
            pruned_stats["pending_interactions"] = len(res_pi.data) if res_pi.data else 0
        except KeyError:
            pass

        logger.info("retention_pruned_tokens", **pruned_stats)
        return pruned_stats

    async def expire_stale_commitments_and_followups(
        self, followup_grace_days: int = 3
    ) -> dict[str, int]:
        """Idempotently mark genuinely expired commitments/follow-ups as 'expired'.

        Never sets followups.resolved=True on expired items.
        """
        now = datetime.now(UTC)
        today_str = now.date().isoformat()
        followup_cutoff = (now - timedelta(days=followup_grace_days)).isoformat()
        stats = {"expired_commitments": 0, "expired_followups": 0}

        try:
            res_c = await (
                self.client.table("commitments")
                .update({"status": "expired"})
                .eq("status", "open")
                .lt("due_date", today_str)
                .execute()
            )
            stats["expired_commitments"] = len(res_c.data) if res_c.data else 0
        except KeyError:
            pass
        except Exception as exc:
            logger.warning("retention_expire_commitments_failed", error=str(exc))

        try:
            res_f = await (
                self.client.table("followups")
                .update({"status": "expired"})
                .eq("status", "open")
                .eq("resolved", False)
                .lt("due_at", followup_cutoff)
                .execute()
            )
            stats["expired_followups"] = len(res_f.data) if res_f.data else 0
        except KeyError:
            pass
        except Exception as exc:
            logger.warning("retention_expire_followups_failed", error=str(exc))

        return stats

    async def run_daily_cleanup(self, retention_days: int = 30) -> dict[str, int]:
        """Run full daily retention cleanup across email bodies, sessions, tokens, and radar."""
        bodies = await self.prune_old_email_bodies(retention_days=retention_days)
        token_stats = await self.prune_expired_tokens_and_sessions()
        radar_stats = await self.expire_stale_commitments_and_followups()
        summary = {"email_bodies": bodies, **token_stats, **radar_stats}
        await record_audit_safe(
            client=self.client,
            action="retention_cleanup",
            entity="system",
            entity_id="daily_retention",
            user_id=None,
            meta=summary,
        )
        logger.info("retention_daily_cleanup_completed", **summary)
        return summary
