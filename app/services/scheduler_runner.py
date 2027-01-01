"""Direct in-process and HTTP-triggered scheduler runner.

Allows running scheduled email syncing, Groq analysis, drafting,
and digest generation without requiring a separate paid worker process.
"""

from datetime import UTC, datetime
from typing import Any

import structlog

from app.core.config import get_settings
from app.core.errors import ConflictError
from app.db.client import get_supabase
from app.db.repos.delivery_repo import DeliveryRepo
from app.db.repos.draft_repo import DraftRepo
from app.db.repos.email_repo import EmailRepo
from app.db.repos.telegram_repo import TelegramRepo
from app.db.repos.user_repo import UserRepo
from app.models.db import UserUpdate
from app.queue.redis import get_redis
from app.queue.worker import run_user_digest, run_user_sync_pipeline
from app.services.approval_service import ApprovalService
from app.services.auth_service import AuthService
from app.services.digest_service import (
    DEFAULT_DIGEST_SLOTS,
    DigestService,
    compute_next_digest_time,
)
from app.services.groq_service import GroqService
from app.services.notification_service import NotificationService
from app.services.scheduled_email_service import ScheduledEmailService
from app.services.sync_service import SyncService

logger = structlog.get_logger("app.services.scheduler_runner")


async def run_direct_sync_cycle(target_user_id: str | None = None) -> dict[str, Any]:
    """Execute one full scheduler cycle directly.

    If target_user_id is provided, syncs only that specific user immediately.
    Otherwise, syncs all active users and dispatches daily digests for due users.
    """
    settings = get_settings()
    client = get_supabase()

    user_repo = UserRepo(client)
    email_repo = EmailRepo(client)
    draft_repo = DraftRepo(client)
    telegram_repo = TelegramRepo(client)

    auth_svc = AuthService(user_repo=user_repo, settings=settings)
    sync_svc = SyncService(
        user_repo=user_repo,
        email_repo=email_repo,
        auth_service=auth_svc,
        settings=settings,
    )
    groq_svc = GroqService(settings=settings)
    approval_svc = ApprovalService(
        draft_repo=draft_repo,
        email_repo=email_repo,
        user_repo=user_repo,
        auth_service=auth_svc,
        settings=settings,
        delivery_repo=DeliveryRepo(client),
    )
    notif_svc = NotificationService(
        user_repo=user_repo,
        email_repo=email_repo,
        draft_repo=draft_repo,
        telegram_repo=telegram_repo,
    )
    digest_svc = DigestService(
        user_repo=user_repo,
        email_repo=email_repo,
        draft_repo=draft_repo,
        telegram_repo=telegram_repo,
        auth_service=auth_svc,
        settings=settings,
    )

    ctx = {
        "user_repo": user_repo,
        "email_repo": email_repo,
        "draft_repo": draft_repo,
        "sync_service": sync_svc,
        "groq_service": groq_svc,
        "approval_service": approval_svc,
        "auth_service": auth_svc,
        "notification_service": notif_svc,
        "digest_service": digest_svc,
        "settings": settings,
    }

    if target_user_id:
        target_user = await user_repo.get_by_id(target_user_id)
        if not target_user or target_user.deleted_at:
            return {
                "status": "not_found",
                "claimed_users": 0,
                "new_emails_synced": 0,
                "drafts_created": 0,
                "results": [],
            }
        sync_res = await run_user_sync_pipeline(ctx, str(target_user.id))
        return {
            "status": "success",
            "claimed_users": 1,
            "new_emails_synced": sync_res.get("new_emails_synced", 0),
            "drafts_created": sync_res.get("drafts_created", 0),
            "emails_analyzed": sync_res.get("emails_analyzed", 0),
            "results": [sync_res],
        }

    # Global cycle: paginate deterministically through all active users and dispatch due digests
    active_users = []
    page_size = 50
    offset = 0
    while True:
        batch = await user_repo.list_active_users(limit=page_size, offset=offset)
        active_users.extend(batch)
        if len(batch) < page_size:
            break
        offset += page_size

    now = datetime.now(UTC)
    results = []
    total_new = 0
    total_drafts = 0

    for user in active_users:
        try:
            prefs = user.prefs or {}
            if prefs.get("gmail_sync_enabled", True) is False:
                logger.debug("direct_sync_skipped_disabled", user_id=str(user.id))
                continue

            # 1. Sync inbox (and run AI/drafts only if personal BYOK Groq key is configured)
            sync_res = await run_user_sync_pipeline(ctx, str(user.id))
            results.append(sync_res)
            total_new += sync_res.get("new_emails_synced", 0)
            total_drafts += sync_res.get("drafts_created", 0)

            # 2. Check if scheduled digest (9 AM / 3 PM / 9 PM IST) is due
            has_groq_key = bool(prefs.get("groq_api_key_encrypted"))
            ai_enabled = prefs.get("ai_processing_enabled", True) is not False
            if not (has_groq_key and ai_enabled):
                continue

            user_tz = user.timezone if user.timezone and user.timezone != "UTC" else "Asia/Kolkata"
            if user.next_digest_at is None:
                next_digest = compute_next_digest_time(
                    digest_time=user.digest_time,
                    user_timezone=user_tz,
                    now=now,
                    digest_slots=DEFAULT_DIGEST_SLOTS,
                )
                await user_repo.update_user(user.id, UserUpdate(next_digest_at=next_digest))
            elif user.next_digest_at <= now:
                next_digest = compute_next_digest_time(
                    digest_time=user.digest_time,
                    user_timezone=user_tz,
                    now=now,
                    digest_slots=DEFAULT_DIGEST_SLOTS,
                )
                claimed = await user_repo.claim_user_digest_slot(
                    user.id,
                    due_before=now,
                    next_digest_at=next_digest,
                )
                if claimed:
                    await run_user_digest(ctx, str(user.id))
        except ConflictError:
            logger.info("direct_sync_user_skipped_locked", user_id=str(user.id))
        except Exception as exc:
            logger.error(
                "direct_sync_user_failed",
                user_id=str(user.id),
                error=str(exc),
            )

    # Dispatch any due user-scheduled outbound emails
    try:
        sched_svc = ScheduledEmailService(client=client, settings=settings)
        await sched_svc.dispatch_due_scheduled_emails()
    except Exception as exc:
        logger.error("direct_scheduled_emails_dispatch_failed", error=str(exc))

    # Dispatch any due Undo Send pending_sends (durable recovery without Redis/ARQ)
    try:
        if approval_svc.delivery_repo is not None:
            due_sends = await approval_svc.delivery_repo.list_due_pending_sends(limit=20)
            for item in due_sends:
                try:
                    await approval_svc.execute_pending_send(item.id, item.user_id)
                except Exception as item_exc:
                    logger.warning(
                        "direct_pending_send_failed",
                        pending_send_id=str(item.id),
                        error=str(item_exc),
                    )
    except Exception as exc:
        logger.error("direct_pending_sends_dispatch_failed", error=str(exc))

    # Record scheduler heartbeat in Redis with TTL for /readyz monitoring
    try:
        redis = get_redis()
        if redis:
            hb_ttl = max(600, settings.IN_PROCESS_SYNC_INTERVAL_SECONDS * 3)
            await redis.setex("scheduler:heartbeat", hb_ttl, datetime.now(UTC).isoformat())
    except Exception:
        pass

    logger.info("direct_sync_cycle_completed", active_users=len(active_users))
    return {
        "status": "success",
        "claimed_users": len(active_users),
        "new_emails_synced": total_new,
        "drafts_created": total_drafts,
        "results": results,
    }
