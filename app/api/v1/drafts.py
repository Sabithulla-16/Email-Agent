"""Draft approval, revision, editing, and sending API endpoints."""

import math
from datetime import timedelta
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field

from app.api.deps import (
    get_auth_service,
    get_current_user,
    get_delivery_repo,
    get_draft_repo,
    get_email_repo,
    get_user_repo,
    verify_csrf,
)
from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.rate_limit import check_rate_limit, rate_limit_draft
from app.db.repos.delivery_repo import DeliveryRepo
from app.db.repos.draft_repo import DraftRepo
from app.db.repos.email_repo import EmailRepo
from app.db.repos.user_repo import UserRepo
from app.models.db import (
    DraftRow,
    DraftStatus,
    DraftVersionRow,
    PendingSendRow,
    UserRow,
)
from app.queue.redis import get_arq_pool
from app.services.approval_service import ApprovalService, resolve_reply_recipient
from app.services.auth_service import AuthService

router = APIRouter(prefix="/drafts", tags=["Drafts & Approvals"])


def get_approval_service(
    draft_repo: Annotated[DraftRepo, Depends(get_draft_repo)],
    email_repo: Annotated[EmailRepo, Depends(get_email_repo)],
    user_repo: Annotated[UserRepo, Depends(get_user_repo)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
) -> ApprovalService:
    return ApprovalService(
        draft_repo=draft_repo,
        email_repo=email_repo,
        user_repo=user_repo,
        auth_service=auth_service,
        delivery_repo=DeliveryRepo(draft_repo.client),
    )


# -----------------------------------------------------------------------------
# Request & Response Schemas
# -----------------------------------------------------------------------------
class DraftGenerateRequest(BaseModel):
    email_id: UUID


class DraftReviseRequest(BaseModel):
    instruction: str = Field(..., min_length=1, max_length=2000, description="Revision instruction")
    tone: str | None = Field(
        None, description="Optional tone preset: shorter, formal, friendly, firm"
    )


class DraftEditRequest(BaseModel):
    body: str = Field(..., min_length=1, max_length=50000, description="Updated draft body text")


class DraftDetailResponse(BaseModel):
    draft: DraftRow
    versions: list[DraftVersionRow]
    destination_email: str | None = None
    reply_to_ignored: str | None = None


# -----------------------------------------------------------------------------
# Endpoints
# -----------------------------------------------------------------------------
@router.get("", response_model=list[DraftRow])
async def list_drafts(
    current_user: Annotated[UserRow, Depends(get_current_user)],
    draft_repo: Annotated[DraftRepo, Depends(get_draft_repo)],
    status_filter: Annotated[DraftStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[DraftRow]:
    """List drafts for the current user, optionally filtered by status with pagination."""
    status_val = status_filter.value if status_filter else None
    return await draft_repo.list_by_user(
        user_id=current_user.id,
        status=status_val,
        limit=limit,
        offset=offset,
    )


@router.get("/{draft_id}", response_model=DraftDetailResponse)
async def get_draft(
    draft_id: UUID,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    draft_repo: Annotated[DraftRepo, Depends(get_draft_repo)],
    email_repo: Annotated[EmailRepo, Depends(get_email_repo)],
) -> DraftDetailResponse:
    """Get draft details including all previous version revisions and real destination."""
    draft = await draft_repo.get_by_id(draft_id, current_user.id)
    if not draft or draft.user_id != current_user.id:
        raise NotFoundError(f"Draft {draft_id} not found")

    versions = await draft_repo.get_versions(draft_id)
    dest_email: str | None = None
    ignored_reply_to: str | None = None
    try:
        email = await email_repo.get_by_id(draft.email_id, current_user.id)
    except Exception:
        email = None
    if email and email.user_id == current_user.id:
        dest_email, mismatch, ignored = resolve_reply_recipient(email)
        if mismatch:
            ignored_reply_to = ignored
    return DraftDetailResponse(
        draft=draft,
        versions=versions,
        destination_email=dest_email,
        reply_to_ignored=ignored_reply_to,
    )


@router.post(
    "/generate",
    response_model=DraftRow,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_csrf)],
)
async def generate_draft(
    payload: DraftGenerateRequest,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    approval_service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> DraftRow:
    """Generate an AI reply draft for a specific email."""
    return await approval_service.generate_draft_for_email(
        email_id=payload.email_id,
        user_id=current_user.id,
    )


@router.post(
    "/{draft_id}/approve",
    response_model=DraftRow,
    dependencies=[Depends(verify_csrf)],
)
async def approve_draft(
    draft_id: UUID,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    approval_service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> DraftRow:
    """Explicitly approve a draft and send it via Gmail."""
    return await approval_service.approve_and_send(
        draft_id=draft_id,
        user_id=current_user.id,
    )


@router.post(
    "/{draft_id}/schedule-send",
    response_model=PendingSendRow,
    dependencies=[Depends(verify_csrf)],
)
async def schedule_draft_send(
    draft_id: UUID,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    approval_service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> PendingSendRow:
    """Approve a draft and schedule it for delayed delivery with an Undo window."""
    pending = await approval_service.schedule_undoable_send(
        draft_id=draft_id,
        user_id=current_user.id,
    )
    delay = max(0, math.ceil((pending.scheduled_send_at - pending.created_at).total_seconds()))
    arq_pool = get_arq_pool()
    if arq_pool is not None:
        await arq_pool.enqueue_job(
            "execute_pending_send_job",
            str(pending.id),
            str(current_user.id),
            _job_id=f"pending_send_{pending.id}",
            _defer_by=timedelta(seconds=delay),
        )
    return pending


@router.get(
    "/pending-sends/{pending_send_id}",
    response_model=PendingSendRow,
)
async def get_pending_send_status(
    pending_send_id: UUID,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    delivery_repo: Annotated[DeliveryRepo, Depends(get_delivery_repo)],
) -> PendingSendRow:
    """Fetch backend-enforced pending send status and scheduled_send_at timestamp."""
    row = await delivery_repo.get_pending_send(pending_send_id, current_user.id)
    if row is None:
        raise NotFoundError(f"Pending send {pending_send_id} not found")
    return row


@router.post(
    "/pending-sends/{pending_send_id}/undo",
    dependencies=[Depends(verify_csrf)],
)
async def undo_pending_send(
    pending_send_id: UUID,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    approval_service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> dict[str, Any]:
    """Atomically cancel a pending send during the Undo window."""
    cancelled, row = await approval_service.cancel_pending_send(
        pending_send_id=pending_send_id,
        user_id=current_user.id,
    )
    if cancelled:
        return {
            "cancelled": True,
            "status": row.status.value if row else "cancelled",
            "message": "Sending cancelled. Your email is still saved in Drafts.",
        }
    return {
        "cancelled": False,
        "status": row.status.value if row else "unknown",
        "message": "Too late to undo. This email is already being sent or has been sent.",
    }


@router.post(
    "/{draft_id}/reconcile",
    response_model=DraftRow,
    dependencies=[Depends(verify_csrf)],
)
async def reconcile_draft_delivery(
    draft_id: UUID,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    approval_service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> DraftRow:
    """Manually reconcile an ambiguous/unresolved draft delivery against Gmail Sent."""
    return await approval_service.reconcile_delivery(
        draft_id=draft_id,
        user_id=current_user.id,
    )


@router.post(
    "/{draft_id}/reject",
    response_model=DraftRow,
    dependencies=[Depends(verify_csrf)],
)
async def reject_draft(
    draft_id: UUID,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    approval_service: Annotated[ApprovalService, Depends(get_approval_service)],
) -> DraftRow:
    """Reject a draft, closing it with REJECTED status."""
    return await approval_service.reject_draft(
        draft_id=draft_id,
        user_id=current_user.id,
    )


@router.post(
    "/{draft_id}/revise",
    response_model=DraftDetailResponse,
    dependencies=[Depends(verify_csrf), Depends(rate_limit_draft)],
)
async def revise_draft(
    draft_id: UUID,
    payload: DraftReviseRequest,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    approval_service: Annotated[ApprovalService, Depends(get_approval_service)],
    draft_repo: Annotated[DraftRepo, Depends(get_draft_repo)],
) -> DraftDetailResponse:
    """Revise a draft using Groq LLM with specific instructions or tone adjustments."""
    settings = get_settings()
    await check_rate_limit(
        f"rl:draft:user:{current_user.id}",
        limit=settings.RATE_LIMIT_DRAFT_PER_HOUR,
        window_seconds=3600,
    )
    ready_draft, new_version = await approval_service.revise_draft(
        draft_id=draft_id,
        user_id=current_user.id,
        instruction=payload.instruction,
        tone=payload.tone,
    )
    all_versions = await draft_repo.get_versions(draft_id)
    return DraftDetailResponse(draft=ready_draft, versions=all_versions)


@router.post(
    "/{draft_id}/edit",
    response_model=DraftDetailResponse,
    dependencies=[Depends(verify_csrf), Depends(rate_limit_draft)],
)
async def edit_draft(
    draft_id: UUID,
    payload: DraftEditRequest,
    current_user: Annotated[UserRow, Depends(get_current_user)],
    approval_service: Annotated[ApprovalService, Depends(get_approval_service)],
    draft_repo: Annotated[DraftRepo, Depends(get_draft_repo)],
) -> DraftDetailResponse:
    """Manually edit the draft body text."""
    settings = get_settings()
    await check_rate_limit(
        f"rl:draft:user:{current_user.id}",
        limit=settings.RATE_LIMIT_DRAFT_PER_HOUR,
        window_seconds=3600,
    )
    draft, new_version = await approval_service.edit_draft_manually(
        draft_id=draft_id,
        user_id=current_user.id,
        new_body=payload.body,
    )
    all_versions = await draft_repo.get_versions(draft_id)
    return DraftDetailResponse(draft=draft, versions=all_versions)
