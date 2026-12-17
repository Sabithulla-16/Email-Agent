"""ARQ background worker for scheduled email sync, Groq analysis, drafting, and digests."""

import inspect
import random
from contextlib import suppress
from datetime import UTC, datetime
from typing import Any

import sentry_sdk
import structlog
from arq import Retry
from arq.connections import RedisSettings
from arq.cron import cron

from app.core.config import get_settings, validate_startup_config
from app.core.logging import setup_logging
from app.core.sentry_scrubber import sentry_before_send
from app.db.client import close_supabase, get_supabase, init_supabase
from app.db.repos.delivery_repo import DeliveryRepo
from app.db.repos.draft_repo import DraftRepo
from app.db.repos.email_repo import EmailRepo
from app.db.repos.rule_repo import RuleRepo
from app.db.repos.telegram_repo import TelegramRepo
from app.db.repos.user_repo import UserRepo
from app.models.db import UserUpdate
from app.services.approval_service import ApprovalService
from app.services.auth_service import AuthService
from app.services.digest_service import (
    DEFAULT_DIGEST_SLOTS,
    DigestService,
    compute_next_digest_time,
)
from app.services.groq_service import GroqService
from app.services.notification_service import NotificationService
from app.services.retention_service import RetentionService
from app.services.scheduled_email_service import ScheduledEmailService
from app.services.sync_service import SyncService

logger = structlog.get_logger("app.queue.worker")


async def startup(ctx: dict[str, Any]) -> None:
    """Initialize logging, Sentry, Supabase client, repositories, and domain services."""
    settings = get_settings()
    validate_startup_config(settings)
    setup_logging(
        is_production=settings.is_production,
        log_level="DEBUG" if settings.DEBUG else "INFO",
    )
    if settings.SENTRY_DSN:
        sentry_sdk.init(  # type: ignore[call-arg]
            dsn=settings.SENTRY_DSN.get_secret_value(),
            environment=settings.ENVIRONMENT,
            traces_sample_rate=0.1 if settings.is_production else 1.0,
            send_default_pii=False,
            before_send=sentry_before_send,
        )
        logger.info("worker_sentry_initialized")
    if settings.ENABLE_IN_PROCESS_SCHEDULER:
        logger.error(
            "dual_scheduler_conflict_detected",
            message="ARQ worker started while ENABLE_IN_PROCESS_SCHEDULER=true",
        )
        if settings.ENVIRONMENT in ("staging", "production"):
            raise RuntimeError(
                "ENABLE_IN_PROCESS_SCHEDULER must be false when running the ARQ worker"
            )
    ctx["settings"] = settings

    redis = ctx.get("redis")
    if redis is not None:
        from contextlib import suppress

        with suppress(Exception):
            await redis.setex("scheduler:worker_active", 600, "1")

    await init_supabase(settings)
    client = get_supabase()

    user_repo = UserRepo(client)
    email_repo = EmailRepo(client)
    draft_repo = DraftRepo(client)
    delivery_repo = DeliveryRepo(client)
    telegram_repo = TelegramRepo(client)
    rule_repo = RuleRepo(client)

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
        delivery_repo=delivery_repo,
    )
    notif_svc = NotificationService(
        user_repo=user_repo,
        email_repo=email_repo,
        draft_repo=draft_repo,
        telegram_repo=telegram_repo,
        settings=settings,
    )
    digest_svc = DigestService(
        user_repo=user_repo,
        email_repo=email_repo,
        draft_repo=draft_repo,
        telegram_repo=telegram_repo,
        auth_service=auth_svc,
        settings=settings,
    )

    ctx["user_repo"] = user_repo
    ctx["email_repo"] = email_repo
    ctx["draft_repo"] = draft_repo
    ctx["delivery_repo"] = delivery_repo
    ctx["telegram_repo"] = telegram_repo
    ctx["rule_repo"] = rule_repo
    ctx["sync_service"] = sync_svc
    ctx["groq_service"] = groq_svc
    ctx["approval_service"] = approval_svc
    ctx["notification_service"] = notif_svc
    ctx["digest_service"] = digest_svc

    logger.info("arq_worker_startup_completed")


async def shutdown(ctx: dict[str, Any]) -> None:
    """Gracefully clear worker lock and terminate client connection pools."""
    redis = ctx.get("redis")
    if redis is not None:
        with suppress(Exception):
            await redis.delete("scheduler:worker_active")
    await close_supabase()
    logger.info("arq_worker_shutdown_completed")


def _retry_delay_seconds(ctx: dict[str, Any]) -> float:
    """Exponential backoff with jitter for ARQ job retries."""
    job_try = int(ctx.get("job_try", 1))
    return float(min(60.0, (2.0**job_try) + random.uniform(0.1, 2.0)))


# -----------------------------------------------------------------------------
# Background Jobs
# -----------------------------------------------------------------------------
async def run_user_sync_pipeline(ctx: dict[str, Any], user_id: str) -> dict[str, Any]:
    """Execute end-to-end user sync pipeline: sync -> analyze -> draft -> notify."""
    sync_svc: SyncService = ctx["sync_service"]
    email_repo: EmailRepo = ctx["email_repo"]
    groq_svc: GroqService = ctx["groq_service"]
    approval_svc: ApprovalService = ctx["approval_service"]
    notif_svc: NotificationService = ctx["notification_service"]
    draft_repo: DraftRepo = ctx["draft_repo"]

    logger.info("starting_user_sync_pipeline", user_id=user_id)

    # 1. Sync emails from Gmail (independent of Telegram link or personal Groq key)
    sync_res = await sync_svc.sync_user_emails(user_id)
    new_count = sync_res.get("synced", sync_res.get("new_emails_synced", 0))

    # 2. Check AI processing eligibility (strict BYOK: never fall back to server GROQ_API_KEY)
    user_repo: Any = ctx.get("user_repo")
    user_groq_key: str | None = None
    auth_svc: Any = ctx.get("auth_service") or getattr(approval_svc, "auth_service", None)
    if user_repo and inspect.iscoroutinefunction(getattr(user_repo, "get_by_id", None)):
        u_row = await user_repo.get_by_id(user_id)
        if u_row and u_row.prefs and u_row.prefs.get("ai_processing_enabled") is False:
            logger.info("worker_pipeline_ai_disabled", user_id=user_id)
            return {
                "user_id": user_id,
                "new_emails_synced": new_count,
                "emails_analyzed": 0,
                "drafts_created": 0,
                "status": "ai_disabled",
            }
        if u_row and not (u_row.prefs and u_row.prefs.get("groq_api_key_encrypted")):
            logger.info("worker_pipeline_skipped_missing_groq_key", user_id=user_id)
            return {
                "user_id": user_id,
                "new_emails_synced": new_count,
                "emails_analyzed": 0,
                "drafts_created": 0,
                "status": "awaiting_groq_key",
            }

    if auth_svc and hasattr(auth_svc, "get_user_groq_api_key"):
        try:
            res_k = auth_svc.get_user_groq_api_key(user_id)
            if hasattr(res_k, "__await__"):
                val = await res_k
            else:
                val = res_k
            if isinstance(val, str) and val.strip():
                user_groq_key = val.strip()
        except Exception as exc:
            logger.warning("worker_get_user_groq_key_failed", user_id=user_id, error=str(exc))

    if not user_groq_key:
        logger.info("worker_pipeline_skipped_unavailable_groq_key", user_id=user_id)
        return {
            "user_id": user_id,
            "new_emails_synced": new_count,
            "emails_analyzed": 0,
            "drafts_created": 0,
            "status": "awaiting_groq_key",
        }

    # 2. Process recent unanalyzed emails for this user (ensure all are digested)
    email_items = await email_repo.list_by_user(user_id=user_id, limit=50)
    analyzed_count = 0
    drafts_created = 0

    for item in email_items:
        existing_analysis = await email_repo.get_analysis(item.id)
        if not existing_analysis:
            full_email = await email_repo.get_by_id(item.id, user_id)
            if not full_email:
                continue

            # Perform Groq LLM analysis using the user's personal BYOK key
            try:
                analysis_data = await groq_svc.analyze_email(full_email, api_key=user_groq_key)
                stored_analysis = await email_repo.upsert_analysis(analysis_data)
                analyzed_count += 1
            except Exception as exc:
                logger.error(
                    "pipeline_email_analysis_failed",
                    email_id=str(full_email.id),
                    error=str(exc),
                )
                continue

            # Check if reply draft should be generated
            if stored_analysis.needs_reply and not any(
                "phishing" in f or "malware" in f for f in stored_analysis.risk_flags
            ):
                try:
                    if hasattr(draft_repo, "get_by_email_id"):
                        res = draft_repo.get_by_email_id(full_email.id)
                        if hasattr(res, "__await__"):
                            existing_draft = await res
                            if existing_draft:
                                logger.info(
                                    "skipping_draft_generation_already_exists",
                                    email_id=str(full_email.id),
                                    draft_id=str(existing_draft.id),
                                )
                                continue

                    draft = await approval_svc.generate_draft_for_email(
                        full_email.id, user_id, api_key=user_groq_key
                    )
                    versions = await draft_repo.get_versions(draft.id)
                    if versions:
                        await notif_svc.notify_new_draft(
                            draft=draft,
                            version=versions[-1],
                            email=full_email,
                            analysis=stored_analysis,
                        )
                        drafts_created += 1
                except Exception as exc:
                    logger.error(
                        "pipeline_draft_generation_failed",
                        email_id=str(full_email.id),
                        error=str(exc),
                    )

    return {
        "user_id": user_id,
        "new_emails_synced": new_count,
        "emails_analyzed": analyzed_count,
        "drafts_created": drafts_created,
    }


async def run_user_digest(ctx: dict[str, Any], user_id: str) -> dict[str, Any]:
    """Execute daily digest compilation and dispatch for a user with bounded retry."""
    structlog.contextvars.bind_contextvars(job_id=ctx.get("job_id", "digest"), user_id=user_id)
    digest_svc: DigestService = ctx["digest_service"]
    try:
        return await digest_svc.generate_and_dispatch_digest(user_id)
    except Exception as exc:
        logger.warning("user_digest_job_retrying", user_id=user_id, error=str(exc))
        raise Retry(defer=_retry_delay_seconds(ctx)) from exc


async def scheduler_cron_job(ctx: dict[str, Any]) -> dict[str, Any]:
    """Periodic 5-minute scheduler.

    Claims due users in batches, atomically advances digest slots, and enqueues jobs.
    """
    user_repo: UserRepo = ctx["user_repo"]
    redis = ctx.get("redis")
    now = datetime.now(UTC)

    if redis:
        from contextlib import suppress

        with suppress(Exception):
            await redis.setex("scheduler:worker_active", 600, "1")

    claimed_count = 0
    seen_ids: set[str] = set()
    batch_limit = 50

    for _ in range(20):
        due_users = await user_repo.claim_due_users(limit=batch_limit)
        if not due_users:
            break
        new_in_batch = [u for u in due_users if str(u.id) not in seen_ids]
        if not new_in_batch:
            break

        for user in new_in_batch:
            uid_str = str(user.id)
            seen_ids.add(uid_str)

            # Gmail sync is independent of Telegram or personal Groq key;
            # digest generation requires a personal Groq key (unless AI is disabled).
            prefs = user.prefs or {}
            has_groq_key = bool(prefs.get("groq_api_key_encrypted"))
            ai_enabled = prefs.get("ai_processing_enabled", True) is not False

            if has_groq_key and ai_enabled:
                # 1. Atomically claim digest slot before enqueuing
                user_tz = (
                    user.timezone if user.timezone and user.timezone != "UTC" else "Asia/Kolkata"
                )
                next_digest = compute_next_digest_time(
                    digest_time=user.digest_time,
                    user_timezone=user_tz,
                    now=now,
                    digest_slots=DEFAULT_DIGEST_SLOTS,
                )
                slot_claimed = await user_repo.claim_user_digest_slot(
                    user.id,
                    due_before=now,
                    next_digest_at=next_digest,
                )
                if slot_claimed:
                    claimed_count += 1
                    digest_job_id = f"digest_{user.id}_{now.strftime('%Y%m%d%H%M')}"
                    if redis:
                        try:
                            await redis.enqueue_job(
                                "run_user_digest",
                                uid_str,
                                _job_id=digest_job_id,
                            )
                        except Exception as exc:
                            logger.error(
                                "worker_enqueue_digest_failed", user_id=uid_str, error=str(exc)
                            )

            # 2. Enqueue hourly sync job if Gmail sync is enabled for this user
            if prefs.get("gmail_sync_enabled", True) is not False and redis:
                sync_job_id = f"sync_{user.id}_{now.strftime('%Y%m%d%H')}"
                try:
                    await redis.enqueue_job(
                        "run_user_sync_pipeline",
                        uid_str,
                        _job_id=sync_job_id,
                    )
                except Exception as exc:
                    logger.error("worker_enqueue_sync_failed", user_id=uid_str, error=str(exc))

        if len(due_users) < batch_limit:
            break

    # Every 5 minutes: enqueue incremental sync for all active linked users and backfill
    # next_digest_at if NULL so 9 AM / 3 PM / 9 PM IST digests fire reliably.
    list_active_fn = getattr(user_repo, "list_active_users", None)
    synced_users = 0
    if inspect.iscoroutinefunction(list_active_fn):
        offset = 0
        bucket_5m = now.strftime("%Y%m%d%H") + f"{(now.minute // 5) * 5:02d}"
        while True:
            active_batch = await list_active_fn(limit=batch_limit, offset=offset)
            if not active_batch:
                break
            for user in active_batch:
                uid_str = str(user.id)
                prefs = user.prefs or {}
                if prefs.get("gmail_sync_enabled", True) is False:
                    continue

                if getattr(user, "next_digest_at", None) is None:
                    update_fn = getattr(user_repo, "update_user", None)
                    if inspect.iscoroutinefunction(update_fn):
                        user_tz = (
                            user.timezone
                            if user.timezone and user.timezone != "UTC"
                            else "Asia/Kolkata"
                        )
                        init_next = compute_next_digest_time(
                            digest_time=user.digest_time,
                            user_timezone=user_tz,
                            now=now,
                            digest_slots=DEFAULT_DIGEST_SLOTS,
                        )
                        await update_fn(user.id, UserUpdate(next_digest_at=init_next))

                if redis:
                    try:
                        await redis.enqueue_job(
                            "run_user_sync_pipeline",
                            uid_str,
                            _job_id=f"sync_{user.id}_{bucket_5m}",
                        )
                        synced_users += 1
                    except Exception as exc:
                        logger.error("worker_enqueue_sync_failed", user_id=uid_str, error=str(exc))

            if len(active_batch) < batch_limit:
                break
            offset += batch_limit

    # Dispatch any due user-scheduled outbound emails
    try:
        await ScheduledEmailService(settings=ctx.get("settings")).dispatch_due_scheduled_emails()
    except Exception as exc:
        logger.error("worker_scheduled_emails_dispatch_failed", error=str(exc))

    # Set scheduler heartbeat key with TTL for /readyz monitoring
    if redis:
        from contextlib import suppress

        with suppress(Exception):
            await redis.setex("scheduler:heartbeat", 600, now.isoformat())

    logger.info(
        "scheduler_cron_run_finished",
        claimed_users=claimed_count,
        synced_users=synced_users,
    )
    return {"claimed_users": claimed_count, "synced_users": synced_users}


async def retention_cron_job(ctx: dict[str, Any]) -> dict[str, int]:
    """Daily retention cleanup cron job with bounded retry on failure."""
    structlog.contextvars.bind_contextvars(job_id=ctx.get("job_id", "retention"))
    svc = RetentionService(client=get_supabase())
    try:
        return await svc.run_daily_cleanup()
    except Exception as exc:
        logger.error("retention_cron_job_failed", error=str(exc))
        raise Retry(defer=_retry_delay_seconds(ctx)) from exc


# -----------------------------------------------------------------------------
# Worker Settings Class for CLI execution: `arq app.queue.worker.WorkerSettings`
# -----------------------------------------------------------------------------
class WorkerSettings:
    functions = [run_user_sync_pipeline, run_user_digest, scheduler_cron_job, retention_cron_job]
    cron_jobs = [
        cron(scheduler_cron_job, minute=set(range(0, 60, 5))),
        cron(retention_cron_job, hour={3}, minute={0}),
    ]
    redis_settings = RedisSettings.from_dsn(get_settings().REDIS_URL)
    max_tries = 3
    retry_jobs = True
    job_timeout = 180
    on_startup = startup
    on_shutdown = shutdown
