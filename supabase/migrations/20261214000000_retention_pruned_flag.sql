-- Additive migration for WP-5 (MEDIUM-3): idempotent retention pruning flag on emails
ALTER TABLE public.emails
    ADD COLUMN IF NOT EXISTS pruned BOOLEAN NOT NULL DEFAULT false;

CREATE INDEX IF NOT EXISTS idx_emails_unpruned_received
    ON public.emails(received_at)
    WHERE pruned = false;
