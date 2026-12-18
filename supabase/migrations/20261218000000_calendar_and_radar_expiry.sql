-- Google Calendar events, reminder state machine, and /radar expiry semantics

-- 1. Extend commitments.status CHECK to support 'expired'
ALTER TABLE public.commitments DROP CONSTRAINT IF EXISTS commitments_status_check;
ALTER TABLE public.commitments
    ADD CONSTRAINT commitments_status_check CHECK (
        status IN ('open', 'fulfilled', 'cancelled', 'expired')
    );

-- 2. Extend followups with explicit status ('open', 'resolved', 'expired')
ALTER TABLE public.followups
    ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'open'
    CHECK (status IN ('open', 'resolved', 'expired'));

UPDATE public.followups SET status = 'resolved' WHERE resolved = true AND status = 'open';

-- 3. Calendar events (approval-gated email events & manual /event creations)
CREATE TABLE IF NOT EXISTS public.calendar_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    email_id UUID REFERENCES public.emails(id) ON DELETE SET NULL,
    google_event_id TEXT,
    html_link TEXT,
    title TEXT NOT NULL,
    start_at TIMESTAMPTZ NOT NULL,
    end_at TIMESTAMPTZ NOT NULL,
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    location TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    participants JSONB NOT NULL DEFAULT '[]'::jsonb,
    conflict_summary TEXT,
    status TEXT NOT NULL DEFAULT 'pending_approval' CHECK (status IN (
        'pending_approval',
        'editing',
        'created',
        'cancelled',
        'skipped',
        'expired'
    )),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_calendar_events_user_start
    ON public.calendar_events(user_id, start_at);
CREATE INDEX IF NOT EXISTS idx_calendar_events_user_status
    ON public.calendar_events(user_id, status);
CREATE UNIQUE INDEX IF NOT EXISTS uq_calendar_events_user_email
    ON public.calendar_events(user_id, email_id)
    WHERE email_id IS NOT NULL;

CREATE TRIGGER trg_calendar_events_updated_at
    BEFORE UPDATE ON public.calendar_events
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

ALTER TABLE public.calendar_events ENABLE ROW LEVEL SECURITY;

CREATE POLICY calendar_events_select_own ON public.calendar_events
    FOR SELECT TO authenticated
    USING ((SELECT auth.uid()) = user_id);

-- 4. Calendar reminders (morning digest & 30-min pre-meeting reminders)
CREATE TABLE IF NOT EXISTS public.calendar_reminders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    calendar_event_id UUID REFERENCES public.calendar_events(id) ON DELETE CASCADE,
    google_event_id TEXT NOT NULL,
    event_title TEXT NOT NULL,
    event_start_at TIMESTAMPTZ NOT NULL,
    event_end_at TIMESTAMPTZ NOT NULL,
    event_location TEXT NOT NULL DEFAULT '',
    html_link TEXT,
    related_email_id UUID REFERENCES public.emails(id) ON DELETE SET NULL,
    reminder_type TEXT NOT NULL CHECK (reminder_type IN ('morning', 'pre_meeting_30m')),
    scheduled_for TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN (
        'pending',
        'sending',
        'sent',
        'failed',
        'cancelled',
        'expired'
    )),
    attempt_count INT NOT NULL DEFAULT 0,
    last_failure TEXT,
    sent_at TIMESTAMPTZ,
    telegram_message_id BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_calendar_reminders_due
    ON public.calendar_reminders(status, scheduled_for)
    WHERE status IN ('pending', 'failed');
CREATE INDEX IF NOT EXISTS idx_calendar_reminders_user
    ON public.calendar_reminders(user_id, reminder_type, event_start_at);

-- Prevent duplicate morning or pre_meeting_30m reminders per user+google_event+start_at
CREATE UNIQUE INDEX IF NOT EXISTS uq_calendar_reminders_dedup
    ON public.calendar_reminders(user_id, google_event_id, reminder_type, event_start_at);

CREATE TRIGGER trg_calendar_reminders_updated_at
    BEFORE UPDATE ON public.calendar_reminders
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

ALTER TABLE public.calendar_reminders ENABLE ROW LEVEL SECURITY;

CREATE POLICY calendar_reminders_select_own ON public.calendar_reminders
    FOR SELECT TO authenticated
    USING ((SELECT auth.uid()) = user_id);
