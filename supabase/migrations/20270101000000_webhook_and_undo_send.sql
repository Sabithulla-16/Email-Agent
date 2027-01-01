-- Telegram webhook update state tracking, dead-lettering, and persistent Undo Send

-- 1. Telegram Webhook Updates & Dead Letters
CREATE TABLE IF NOT EXISTS public.telegram_updates (
    update_id BIGINT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('processing', 'completed', 'failed')),
    attempt_count INT NOT NULL DEFAULT 1,
    last_error TEXT,
    locked_until TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_telegram_updates_status_locked
    ON public.telegram_updates (status, locked_until);

CREATE TABLE IF NOT EXISTS public.telegram_dead_letters (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    update_id BIGINT NOT NULL,
    payload_json JSONB NOT NULL,
    error_type TEXT NOT NULL,
    error_detail TEXT NOT NULL,
    attempt_count INT NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_telegram_dead_letters_update_id
    ON public.telegram_dead_letters (update_id, created_at DESC);

ALTER TABLE public.telegram_updates ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.telegram_dead_letters ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS service_role_all_telegram_updates ON public.telegram_updates;
CREATE POLICY service_role_all_telegram_updates
    ON public.telegram_updates
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

DROP POLICY IF EXISTS service_role_all_telegram_dead_letters ON public.telegram_dead_letters;
CREATE POLICY service_role_all_telegram_dead_letters
    ON public.telegram_dead_letters
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

CREATE OR REPLACE FUNCTION public.claim_telegram_update(
    p_update_id BIGINT,
    p_lease_seconds INT DEFAULT 120
)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_existing public.telegram_updates%ROWTYPE;
    v_now TIMESTAMPTZ := now();
    v_lease TIMESTAMPTZ := v_now + make_interval(secs => GREATEST(10, p_lease_seconds));
BEGIN
    INSERT INTO public.telegram_updates (update_id, status, attempt_count, locked_until, updated_at)
    VALUES (p_update_id, 'processing', 1, v_lease, v_now)
    ON CONFLICT (update_id) DO NOTHING;

    IF FOUND THEN
        RETURN 'acquired';
    END IF;

    SELECT * INTO v_existing
    FROM public.telegram_updates
    WHERE update_id = p_update_id
    FOR UPDATE;

    IF v_existing.status = 'completed' THEN
        RETURN 'already_completed';
    END IF;

    IF v_existing.status = 'processing'
       AND v_existing.locked_until IS NOT NULL
       AND v_existing.locked_until > v_now THEN
        RETURN 'in_progress';
    END IF;

    UPDATE public.telegram_updates
    SET status = 'processing',
        attempt_count = v_existing.attempt_count + 1,
        locked_until = v_lease,
        updated_at = v_now
    WHERE update_id = p_update_id;

    RETURN 'acquired';
END;
$$;

-- 2. Extend delivery_operations status to allow 'cancelled'
ALTER TABLE public.delivery_operations
    DROP CONSTRAINT IF EXISTS delivery_operations_status_check;

ALTER TABLE public.delivery_operations
    ADD CONSTRAINT delivery_operations_status_check
    CHECK (status IN ('pending', 'sending', 'sent', 'failed', 'unknown', 'reconciliation_required', 'cancelled'));

-- 3. Persistent Pending Sends (Undo Send with backend-enforced countdown)
CREATE TABLE IF NOT EXISTS public.pending_sends (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    draft_id UUID NOT NULL REFERENCES public.drafts(id) ON DELETE CASCADE,
    delivery_operation_id UUID REFERENCES public.delivery_operations(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'sending', 'sent', 'cancelled', 'failed', 'reconciliation_required')
    ),
    scheduled_send_at TIMESTAMPTZ NOT NULL,
    telegram_chat_id BIGINT,
    telegram_message_id BIGINT,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    cancelled_at TIMESTAMPTZ,
    sent_at TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_pending_sends_active_draft
    ON public.pending_sends (draft_id)
    WHERE status IN ('pending', 'sending');

CREATE INDEX IF NOT EXISTS idx_pending_sends_due
    ON public.pending_sends (status, scheduled_send_at)
    WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS idx_pending_sends_user_status
    ON public.pending_sends (user_id, status, scheduled_send_at);

ALTER TABLE public.pending_sends ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS users_manage_own_pending_sends ON public.pending_sends;
CREATE POLICY users_manage_own_pending_sends
    ON public.pending_sends
    FOR ALL
    TO authenticated
    USING (auth.uid() = user_id)
    WITH CHECK (auth.uid() = user_id);

DROP POLICY IF EXISTS service_role_all_pending_sends ON public.pending_sends;
CREATE POLICY service_role_all_pending_sends
    ON public.pending_sends
    FOR ALL
    TO service_role
    USING (true)
    WITH CHECK (true);

CREATE OR REPLACE FUNCTION public.claim_pending_send_for_sending(
    p_pending_send_id UUID,
    p_user_id UUID
)
RETURNS SETOF public.pending_sends
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    RETURN QUERY
    UPDATE public.pending_sends
    SET status = 'sending',
        updated_at = now()
    WHERE id = p_pending_send_id
      AND user_id = p_user_id
      AND status = 'pending'
    RETURNING *;
END;
$$;

CREATE OR REPLACE FUNCTION public.cancel_pending_send(
    p_pending_send_id UUID,
    p_user_id UUID
)
RETURNS SETOF public.pending_sends
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    RETURN QUERY
    UPDATE public.pending_sends
    SET status = 'cancelled',
        cancelled_at = now(),
        updated_at = now()
    WHERE id = p_pending_send_id
      AND user_id = p_user_id
      AND status = 'pending'
    RETURNING *;
END;
$$;
