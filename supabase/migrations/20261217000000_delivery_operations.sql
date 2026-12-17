-- Persistent outbound Gmail delivery operations & attempt history
-- Supports idempotent delivery tracking, ambiguous timeout handling, and Sent-message reconciliation.

-- 1. Extend drafts.status CHECK constraint to allow unknown and reconciliation_required
ALTER TABLE public.drafts DROP CONSTRAINT IF EXISTS drafts_status_check;
ALTER TABLE public.drafts
    ADD CONSTRAINT drafts_status_check CHECK (status IN (
        'draft_generated',
        'pending_approval',
        'approved',
        'sending',
        'sent',
        'failed',
        'unknown',
        'reconciliation_required',
        'rejected',
        'revising',
        'expired'
    ));

-- 2. Delivery operations ledger
CREATE TABLE IF NOT EXISTS public.delivery_operations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    operation_id TEXT UNIQUE NOT NULL,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    draft_id UUID REFERENCES public.drafts(id) ON DELETE CASCADE,
    scheduled_email_id UUID REFERENCES public.scheduled_emails(id) ON DELETE CASCADE,
    idempotency_key TEXT NOT NULL,
    mime_payload_hash TEXT NOT NULL,
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL DEFAULT '',
    thread_id TEXT,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN (
        'pending',
        'sending',
        'sent',
        'failed',
        'unknown',
        'reconciliation_required'
    )),
    sent_gmail_msg_id TEXT,
    failure_reason TEXT,
    attempt_count INT NOT NULL DEFAULT 0,
    last_attempt_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_delivery_operations_user_status
    ON public.delivery_operations(user_id, status);
CREATE INDEX IF NOT EXISTS idx_delivery_operations_draft_id
    ON public.delivery_operations(draft_id);

-- Prevent concurrent/duplicate active or completed delivery operations for the same draft
CREATE UNIQUE INDEX IF NOT EXISTS uq_delivery_operations_active_draft
    ON public.delivery_operations(draft_id)
    WHERE draft_id IS NOT NULL AND status IN ('pending', 'sending', 'sent', 'unknown', 'reconciliation_required');

CREATE TRIGGER trg_delivery_operations_updated_at
    BEFORE UPDATE ON public.delivery_operations
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

ALTER TABLE public.delivery_operations ENABLE ROW LEVEL SECURITY;

CREATE POLICY delivery_operations_select_own ON public.delivery_operations
    FOR SELECT TO authenticated
    USING ((SELECT auth.uid()) = user_id);

-- 3. Delivery attempt history
CREATE TABLE IF NOT EXISTS public.delivery_attempts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    delivery_operation_id UUID NOT NULL REFERENCES public.delivery_operations(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    attempt_number INT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN (
        'sending',
        'sent',
        'failed',
        'unknown',
        'reconciled_sent',
        'reconciled_not_found'
    )),
    gmail_msg_id TEXT,
    error_code TEXT,
    error_detail TEXT,
    duration_ms INT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_delivery_attempts_op_id
    ON public.delivery_attempts(delivery_operation_id, attempt_number);
CREATE INDEX IF NOT EXISTS idx_delivery_attempts_user_id
    ON public.delivery_attempts(user_id);

ALTER TABLE public.delivery_attempts ENABLE ROW LEVEL SECURITY;

CREATE POLICY delivery_attempts_select_own ON public.delivery_attempts
    FOR SELECT TO authenticated
    USING ((SELECT auth.uid()) = user_id);
