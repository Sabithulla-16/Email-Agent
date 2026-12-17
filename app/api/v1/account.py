"""GDPR Account Export and Deletion API Endpoints."""

import json
from datetime import UTC, datetime
from typing import Annotated, Any, cast
from uuid import UUID

import httpx
import structlog
from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import (
    get_auth_service,
    get_current_user,
    get_user_repo,
    verify_csrf,
)
from app.core.config import Settings, get_settings
from app.core.rate_limit import rate_limit_export
from app.db.client import get_supabase
from app.db.repos.email_repo import EmailRepo
from app.db.repos.user_repo import UserRepo
from app.models.db import UserRow
from app.services.audit_service import record_audit_safe
from app.services.auth_service import AuthService

logger = structlog.get_logger("app.api.v1.account")
router = APIRouter(prefix="/account", tags=["Account & Privacy"])

GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
MAX_EXPORT_BYTES = 5 * 1024 * 1024  # 5 MiB egress cap per export response


async def delete_user_account_data(
    user_id: UUID | str,
    user_repo: UserRepo,
    auth_service: AuthService,
) -> dict[str, Any]:
    """Set tombstone, revoke Google OAuth token, purge Redis keys, and delete all user data."""
    uid = str(user_id)
    client = user_repo.client

    # 0. Tombstone user immediately so running syncs / queued jobs abort and cannot recreate rows
    try:
        await (
            client.table("users")
            .update({"deleted_at": datetime.now(UTC).isoformat()})
            .eq("id", uid)
            .execute()
        )
    except Exception as exc:
        logger.warning("account_delete_tombstone_error", user_id=uid, error=str(exc))

    # 1. Best-effort Google refresh token revocation
    try:
        oauth_row = await user_repo.get_oauth_token(uid)
        if oauth_row and oauth_row.refresh_token_enc:
            refresh_token = auth_service.vault.decrypt(
                oauth_row.refresh_token_enc, oauth_row.key_version
            )
            async with httpx.AsyncClient(timeout=10.0) as http_client:
                await http_client.post(GOOGLE_REVOKE_URL, params={"token": refresh_token})
    except Exception as exc:
        logger.warning("google_token_revoke_best_effort_failed", user_id=uid, error=str(exc))

    # 2. Best-effort Redis cache / rate-limit key purge
    try:
        from app.queue.redis import get_redis

        redis = get_redis()
        if redis is not None:
            await redis.delete(f"gmail_access_token:{uid}")
            day_str = datetime.now(UTC).strftime("%Y-%m-%d")
            await redis.delete(
                f"sync_calls:{uid}:{day_str}",
                f"llm_calls:{uid}:{day_str}",
                f"rl:export:user:{uid}",
                f"rl:sync:user:{uid}",
                f"rl:qa:user:{uid}",
                f"rl:draft:user:{uid}",
            )
    except Exception as exc:
        logger.warning("account_delete_redis_purge_error", user_id=uid, error=str(exc))

    # 3. Delete user-owned records across tables (order respects FK constraints)
    tables_by_user = [
        "scheduled_emails",
        "drafts",
        "emails",
        "rules",
        "sessions",
        "oauth_tokens",
        "telegram_links",
        "sync_state",
    ]
    for tbl in tables_by_user:
        try:
            await client.table(tbl).delete().eq("user_id", uid).execute()
        except Exception as exc:
            logger.warning("account_delete_table_error", table=tbl, user_id=uid, error=str(exc))

    # Delete the user row itself
    await client.table("users").delete().eq("id", uid).execute()

    # 3. Record PII-free audit event
    await record_audit_safe(
        client=client,
        action="account_deleted",
        entity="account",
        entity_id=uid,
        user_id=None,
        meta={"deleted_at": datetime.now(UTC).isoformat()},
    )
    return {"status": "deleted", "user_id": uid}


@router.get("/export")
async def export_account_data(
    current_user: Annotated[UserRow, Depends(get_current_user)],
    format: Annotated[str, Query(pattern="^(json|csv)$")] = "json",
) -> Any:
    """Export the authenticated user's own data as JSON (default) or lightweight CSV."""
    uid = str(current_user.id)
    await rate_limit_export(uid)
    client = get_supabase()

    if format == "csv":
        from app.services.export_service import build_user_export_csv

        csv_bytes, _, _ = await build_user_export_csv(client, uid)
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="email_report.csv"'},
        )

    email_repo = EmailRepo(client)

    emails_res = (
        await client.table("emails")
        .select(
            "id,gmail_msg_id,thread_id,sender,sender_email,reply_to,subject,"
            "snippet,body_clean,list_unsubscribe,received_at,labels,pruned"
        )
        .eq("user_id", uid)
        .order("received_at", desc=True)
        .limit(500)
        .execute()
    )
    raw_emails = cast(list[dict[str, Any]], emails_res.data or [])
    decrypted_emails = [email_repo.decrypt_email_dict(row) for row in raw_emails]

    drafts_res = (
        await client.table("drafts")
        .select("id,email_id,status,created_at,updated_at")
        .eq("user_id", uid)
        .order("created_at", desc=True)
        .limit(500)
        .execute()
    )
    rules_res = (
        await client.table("rules")
        .select("id,condition,action,trust_level,enabled,created_at")
        .eq("user_id", uid)
        .execute()
    )
    tg_res = (
        await client.table("telegram_links")
        .select("chat_id,is_active,linked_at")
        .eq("user_id", uid)
        .execute()
    )
    notif_prefs_res = (
        await client.table("notification_prefs")
        .select("channel,quiet_start,quiet_end,minimal_mode,snoozed_until,digest_enabled")
        .eq("user_id", uid)
        .execute()
    )
    scheduled_res = (
        await client.table("scheduled_emails")
        .select("id,scheduled_at,status,sent_gmail_msg_id,created_at")
        .eq("user_id", uid)
        .limit(500)
        .execute()
    )
    tasks_res = (
        await client.table("tasks")
        .select("id,title,due_date,status,created_at")
        .eq("user_id", uid)
        .limit(500)
        .execute()
    )
    reminders_res = (
        await client.table("reminders")
        .select("id,remind_at,note,triggered,created_at")
        .eq("user_id", uid)
        .limit(500)
        .execute()
    )
    followups_res = (
        await client.table("followups")
        .select("id,recipient,subject,due_at,resolved,created_at")
        .eq("user_id", uid)
        .limit(500)
        .execute()
    )

    payload: dict[str, Any] = {
        "exported_at": datetime.now(UTC).isoformat(),
        "truncated": False,
        "user": {
            "id": uid,
            "email": current_user.email,
            "name": current_user.name,
            "timezone": current_user.timezone,
            "digest_time": current_user.digest_time,
            "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
        },
        "emails": decrypted_emails,
        "drafts": drafts_res.data or [],
        "rules": rules_res.data or [],
        "telegram_links": tg_res.data or [],
        "notification_prefs": notif_prefs_res.data or [],
        "scheduled_emails": scheduled_res.data or [],
        "tasks": tasks_res.data or [],
        "reminders": reminders_res.data or [],
        "followups": followups_res.data or [],
    }

    while (
        len(json.dumps(payload, default=str).encode("utf-8")) > MAX_EXPORT_BYTES
        and payload["emails"]
    ):
        payload["emails"].pop()
        payload["truncated"] = True

    await record_audit_safe(
        client=client,
        action="data_exported",
        entity="account",
        entity_id=uid,
        user_id=uid,
        meta={"emails_count": len(payload["emails"]), "truncated": payload["truncated"]},
    )

    return payload


@router.delete("", status_code=status.HTTP_200_OK, dependencies=[Depends(verify_csrf)])
async def delete_account(
    response: Response,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    user_repo: Annotated[UserRepo, Depends(get_user_repo)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Permanently delete the authenticated user's account and revoke Google OAuth."""
    res = await delete_user_account_data(
        user_id=current_user.id,
        user_repo=user_repo,
        auth_service=auth_service,
    )
    is_secure = settings.ENVIRONMENT in ("staging", "production")
    response.delete_cookie(
        "session_token", path="/", httponly=True, secure=is_secure, samesite="lax"
    )
    response.delete_cookie("csrf_token", path="/", httponly=False, secure=is_secure, samesite="lax")
    return res
