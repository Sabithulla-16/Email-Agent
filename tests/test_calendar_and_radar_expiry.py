"""Tests for Google Calendar integration, reminders, /radar 3-day cutoff, and batch get_by_ids."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.vault import TokenVault
from app.db.repos.email_repo import EmailRepo
from app.models.db import (
    CalendarEventRow,
    CalendarEventStatus,
    CalendarReminderRow,
    CalendarReminderStatus,
    CalendarReminderType,
)
from app.queue.worker import calendar_reminders_cron_job
from app.services.calendar_service import (
    CalendarService,
    format_morning_schedule_section,
    parse_event_input,
)
from app.services.followup_service import FollowupService
from app.services.retention_service import RetentionService


def test_parse_event_input_formats() -> None:
    fixed_now = datetime(2026, 12, 18, 9, 0, tzinfo=UTC)

    t1, s1, e1 = parse_event_input(
        "Design Review tomorrow 3pm", user_timezone="Asia/Kolkata", now=fixed_now
    )
    assert t1 == "Design Review"
    assert (e1 - s1) == timedelta(hours=1)
    assert s1.hour == 9 and s1.minute == 30  # 15:00 IST == 09:30 UTC

    t2, s2, e2 = parse_event_input(
        "Project Discussion | 2026-12-20 15:00", user_timezone="Asia/Kolkata", now=fixed_now
    )
    assert t2 == "Project Discussion"
    assert (e2 - s2) == timedelta(hours=1)

    t3, s3, e3 = parse_event_input(
        "Webinar | 22nd December 2026 4PM-5:30PM", user_timezone="Asia/Kolkata", now=fixed_now
    )
    assert t3 == "Webinar"
    assert (e3 - s3) == timedelta(minutes=90)

    # Partial edit preserves existing title and date
    t4, s4, e4 = parse_event_input(
        "4pm",
        user_timezone="Asia/Kolkata",
        now=fixed_now,
        default_title="Existing Title",
        default_start_at=s3,
        default_duration_mins=45,
    )
    assert t4 == "Existing Title"
    assert s4.date() == s3.date()
    assert (e4 - s4) == timedelta(minutes=45)


def test_format_morning_schedule_section() -> None:
    empty = format_morning_schedule_section([], [], tz_name="Asia/Kolkata")
    assert "No Calendar events scheduled for today." in empty

    perm = format_morning_schedule_section([], [], tz_name="Asia/Kolkata", permission_missing=True)
    assert "/reconnect" in perm

    events = [
        {
            "summary": "Team Stand-up",
            "location": "Room A",
            "start": {"dateTime": "2026-12-18T09:00:00+05:30"},
            "end": {"dateTime": "2026-12-18T09:30:00+05:30"},
        }
    ]
    rendered = format_morning_schedule_section(events, [], tz_name="Asia/Kolkata")
    assert "TODAY'S SCHEDULE" in rendered
    assert "Team Stand-up" in rendered
    assert "Room A" in rendered


@pytest.mark.asyncio
async def test_radar_hides_old_emails_but_keeps_valid_commitments(monkeypatch) -> None:
    vault = TokenVault(
        Settings(
            ENVIRONMENT="test",
            APP_SECRET_KEY="a" * 40,
            TOKEN_ENCRYPTION_KEY="k" * 32,
        )
    )
    monkeypatch.setattr("app.services.followup_service.get_token_vault", lambda: vault)

    uid = uuid4()
    now = datetime.now(UTC)
    old_email_id = uuid4()
    fresh_email_id = uuid4()

    email_repo = MagicMock()
    email_repo.list_by_user = AsyncMock(
        return_value=[
            SimpleNamespace(
                id=old_email_id,
                sender="Old",
                subject="4 days ago",
                received_at=now - timedelta(days=4),
            ),
            SimpleNamespace(
                id=fresh_email_id,
                sender="Fresh",
                subject="Yesterday",
                received_at=now - timedelta(days=1),
            ),
        ]
    )
    email_repo.get_analysis = AsyncMock(
        return_value=SimpleNamespace(needs_reply=True, priority="medium", summary="Reply needed")
    )

    future_due = (now + timedelta(days=5)).date().isoformat()
    commitments_q = MagicMock()
    commitments_q.select.return_value = commitments_q
    commitments_q.eq.return_value = commitments_q
    commitments_q.order.return_value = commitments_q
    commitments_q.execute = AsyncMock(
        return_value=MagicMock(
            data=[
                {
                    "id": str(uuid4()),
                    "email_id": None,
                    "promise": vault.encrypt_field("Promise: send spec"),
                    "promised_to": vault.encrypt_field("Bob"),
                    "due_date": future_due,
                    "created_at": (now - timedelta(days=10)).isoformat(),
                }
            ]
        )
    )

    followups_q = MagicMock()
    followups_q.select.return_value = followups_q
    followups_q.eq.return_value = followups_q
    followups_q.order.return_value = followups_q
    followups_q.limit.return_value = followups_q
    followups_q.execute = AsyncMock(return_value=MagicMock(data=[]))

    client = MagicMock()
    client.table.side_effect = lambda name: commitments_q if name == "commitments" else followups_q

    svc = FollowupService(client=client)
    radar = await svc.get_radar_summary(uid, email_repo=email_repo, max_age_days=3)

    assert len(radar["waiting_on_you"]) == 1
    assert radar["waiting_on_you"][0]["sender"] == "Fresh"
    # Commitment created 10 days ago with future due_date stays open!
    assert len(radar["waiting_on_others"]) == 1
    assert radar["waiting_on_others"][0]["label"] == "Promise: send spec"


@pytest.mark.asyncio
async def test_retention_expires_commitments_and_followups_without_setting_resolved() -> None:
    vault = TokenVault(
        Settings(
            ENVIRONMENT="test",
            APP_SECRET_KEY="a" * 40,
            TOKEN_ENCRYPTION_KEY="k" * 32,
        )
    )
    c_builder = MagicMock()
    c_builder.update.return_value = c_builder
    c_builder.eq.return_value = c_builder
    c_builder.lt.return_value = c_builder
    c_builder.execute = AsyncMock(return_value=MagicMock(data=[{"id": "c1"}]))

    f_builder = MagicMock()
    f_builder.update.return_value = f_builder
    f_builder.eq.return_value = f_builder
    f_builder.lt.return_value = f_builder
    f_builder.execute = AsyncMock(return_value=MagicMock(data=[{"id": "f1"}]))

    client = MagicMock()
    client.table.side_effect = lambda name: c_builder if name == "commitments" else f_builder

    svc = RetentionService(client=client, vault=vault)
    stats = await svc.expire_stale_commitments_and_followups()
    assert stats == {"expired_commitments": 1, "expired_followups": 1}
    # Never mark followups.resolved=True on expiry
    assert f_builder.update.call_args.args[0] == {"status": "expired"}


@pytest.mark.asyncio
async def test_calendar_approve_creates_event_and_schedules_30m_reminder() -> None:
    uid = uuid4()
    eid = uuid4()
    now = datetime.now(UTC)
    start_at = now + timedelta(hours=3)
    end_at = start_at + timedelta(hours=1)
    pending_row = CalendarEventRow(
        id=eid,
        user_id=uid,
        title="Client Discussion",
        start_at=start_at,
        end_at=end_at,
        timezone="Asia/Kolkata",
        location="Conference Room",
        status=CalendarEventStatus.PENDING_APPROVAL,
        created_at=now,
        updated_at=now,
    )
    created_row = pending_row.model_copy(
        update={
            "status": CalendarEventStatus.CREATED,
            "google_event_id": "gcal_123",
            "html_link": "https://calendar.google.com/event?eid=123",
        }
    )

    cal_repo = MagicMock()
    cal_repo.get_event_by_id = AsyncMock(return_value=pending_row)
    cal_repo.update_event_record = AsyncMock(return_value=created_row)
    cal_repo.upsert_reminder = AsyncMock()

    auth_svc = MagicMock()
    auth_svc.get_valid_access_token = AsyncMock(return_value="ya29.token")

    svc = CalendarService(calendar_repo=cal_repo, auth_service=auth_svc)
    with patch("app.services.calendar_service.CalendarClient") as mock_cal_cls:
        mock_cal_cls.return_value.create_event = AsyncMock(
            return_value={
                "id": "gcal_123",
                "htmlLink": "https://calendar.google.com/event?eid=123",
            }
        )
        res = await svc.approve_and_create_event(eid, uid)

    assert res.status == CalendarEventStatus.CREATED
    cal_repo.upsert_reminder.assert_awaited_once()
    assert cal_repo.upsert_reminder.call_args.kwargs["reminder_type"] == (
        CalendarReminderType.PRE_MEETING_30M
    )


@pytest.mark.asyncio
async def test_30m_reminder_cron_marks_sent_only_after_telegram_delivery() -> None:
    uid = uuid4()
    now = datetime.now(UTC)
    rem = CalendarReminderRow(
        id=uuid4(),
        user_id=uid,
        google_event_id="gcal_123",
        event_title="Project Discussion",
        event_start_at=now + timedelta(minutes=25),
        event_end_at=now + timedelta(minutes=85),
        event_location="Conference Room",
        html_link="https://calendar.google.com/event?eid=123",
        reminder_type=CalendarReminderType.PRE_MEETING_30M,
        scheduled_for=now - timedelta(minutes=5),
        status=CalendarReminderStatus.PENDING,
        created_at=now,
        updated_at=now,
    )

    cal_repo = MagicMock()
    cal_repo.expire_overdue_30m_reminders = AsyncMock(return_value=0)
    cal_repo.list_due_reminders = AsyncMock(return_value=[rem])
    cal_repo.claim_reminder_for_sending = AsyncMock(return_value=rem)
    cal_repo.mark_reminder_sent = AsyncMock()
    cal_repo.mark_reminder_failed = AsyncMock()

    user_repo = MagicMock()
    user_repo.get_by_id = AsyncMock(return_value=SimpleNamespace(timezone="Asia/Kolkata"))

    telegram_repo = MagicMock()
    telegram_repo.get_link_by_user_id = AsyncMock(
        return_value=SimpleNamespace(chat_id=99999, is_active=True)
    )

    auth_svc = MagicMock()
    auth_svc.get_valid_access_token = AsyncMock(return_value="ya29.token")

    tg_svc = MagicMock()
    tg_svc.approval_service.auth_service = auth_svc
    tg_svc.telegram_client.send_message = AsyncMock(return_value={"message_id": 555})

    with patch("app.services.calendar_client.CalendarClient") as mock_cal_cls:
        mock_cal_cls.return_value.get_event = AsyncMock(
            return_value={
                "id": "gcal_123",
                "summary": "Project Discussion",
                "start": {"dateTime": rem.event_start_at.isoformat()},
                "end": {"dateTime": rem.event_end_at.isoformat()},
            }
        )
        res = await calendar_reminders_cron_job(
            {
                "calendar_repo": cal_repo,
                "user_repo": user_repo,
                "telegram_repo": telegram_repo,
                "telegram_service": tg_svc,
            }
        )

    assert res["sent"] == 1
    cal_repo.mark_reminder_sent.assert_awaited_once_with(rem.id, uid, telegram_message_id=555)


@pytest.mark.asyncio
async def test_email_repo_get_by_ids_batches_query() -> None:
    uid = uuid4()
    builder = MagicMock()
    builder.select.return_value = builder
    builder.in_.return_value = builder
    builder.eq.return_value = builder
    builder.execute = AsyncMock(return_value=MagicMock(data=[]))
    client = MagicMock()
    client.table.return_value = builder

    repo = EmailRepo(client)
    res = await repo.get_by_ids([uuid4(), uuid4()], uid)
    assert res == []
    builder.in_.assert_called_once()


def test_build_spoken_script_time_of_day_greetings() -> None:
    from app.services.voice_service import build_spoken_script

    morning = build_spoken_script("Sabith", 2, 1, [], [], local_hour=9)
    afternoon = build_spoken_script("Sabith", 2, 1, [], [], local_hour=14)
    evening = build_spoken_script("Sabith", 2, 1, [], [], local_hour=19)

    assert morning.startswith("Good morning Sabith.")
    assert afternoon.startswith("Good afternoon Sabith.")
    assert evening.startswith("Good evening Sabith.")


@pytest.mark.asyncio
async def test_run_user_sync_pipeline_handles_conflict_cleanly() -> None:
    from app.core.errors import ConflictError
    from app.queue.worker import run_user_sync_pipeline

    uid = str(uuid4())
    sync_svc = MagicMock()
    sync_svc.sync_user_emails = AsyncMock(side_effect=ConflictError("Sync already in progress"))
    user_repo = MagicMock()
    user_repo.get_by_id = AsyncMock(return_value=None)

    res = await run_user_sync_pipeline(
        {
            "sync_service": sync_svc,
            "user_repo": user_repo,
            "email_repo": MagicMock(),
            "groq_service": MagicMock(),
            "approval_service": MagicMock(),
            "notification_service": MagicMock(),
            "draft_repo": MagicMock(),
        },
        uid,
    )

    assert res["status"] == "skipped_locked"
    assert res["new_emails_synced"] == 0
