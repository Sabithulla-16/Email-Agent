-- Tenant-scoped RPC enforcement and atomic pending_interactions pop

-- 1. Update transition_draft to optionally enforce p_user_id ownership
CREATE OR REPLACE FUNCTION public.transition_draft(
    p_draft_id UUID,
    p_from_status TEXT,
    p_to_status TEXT,
    p_failure_reason TEXT DEFAULT NULL,
    p_sent_gmail_msg_id TEXT DEFAULT NULL,
    p_user_id UUID DEFAULT NULL
)
RETURNS public.drafts
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_draft public.drafts;
BEGIN
    UPDATE public.drafts
    SET status = p_to_status,
        failure_reason = COALESCE(p_failure_reason, failure_reason),
        sent_gmail_msg_id = COALESCE(p_sent_gmail_msg_id, sent_gmail_msg_id),
        sent_at = CASE WHEN p_to_status = 'sent' THEN now() ELSE sent_at END,
        updated_at = now()
    WHERE id = p_draft_id
      AND status = p_from_status
      AND (p_user_id IS NULL OR user_id = p_user_id)
    RETURNING * INTO v_draft;

    IF v_draft.id IS NOT NULL THEN
        INSERT INTO public.audit_log (user_id, action, entity, entity_id, meta)
        VALUES (
            v_draft.user_id,
            'draft_transition',
            'draft',
            v_draft.id::TEXT,
            jsonb_build_object('from', p_from_status, 'to', p_to_status)
        );
    END IF;

    RETURN v_draft;
END;
$$;

-- 2. Update create_draft_version to optionally enforce p_user_id ownership
CREATE OR REPLACE FUNCTION public.create_draft_version(
    p_draft_id UUID,
    p_body TEXT,
    p_user_instruction TEXT DEFAULT NULL,
    p_source TEXT DEFAULT 'llm',
    p_model TEXT DEFAULT 'llama-3.3-70b-versatile',
    p_user_id UUID DEFAULT NULL
)
RETURNS public.draft_versions
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_next_ver INT;
    v_version public.draft_versions;
BEGIN
    SELECT current_version + 1 INTO v_next_ver
    FROM public.drafts
    WHERE id = p_draft_id
      AND (p_user_id IS NULL OR user_id = p_user_id)
    FOR UPDATE;

    IF v_next_ver IS NULL THEN
        RETURN NULL;
    END IF;

    UPDATE public.drafts
    SET current_version = v_next_ver,
        updated_at = now()
    WHERE id = p_draft_id
      AND (p_user_id IS NULL OR user_id = p_user_id);

    INSERT INTO public.draft_versions (
        draft_id, version, body, user_instruction, source, model
    )
    VALUES (
        p_draft_id, v_next_ver, p_body, p_user_instruction, p_source, p_model
    )
    RETURNING * INTO v_version;

    RETURN v_version;
END;
$$;

-- 3. Atomic pop for pending_interactions (prevents concurrent message race)
CREATE OR REPLACE FUNCTION public.pop_pending_interaction(
    p_chat_id BIGINT
)
RETURNS public.pending_interactions
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_row public.pending_interactions;
BEGIN
    DELETE FROM public.pending_interactions
    WHERE chat_id = p_chat_id
      AND expires_at > now()
    RETURNING * INTO v_row;

    RETURN v_row;
END;
$$;

REVOKE ALL ON FUNCTION public.transition_draft(UUID, TEXT, TEXT, TEXT, TEXT, UUID) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.create_draft_version(UUID, TEXT, TEXT, TEXT, TEXT, UUID) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.pop_pending_interaction(BIGINT) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.transition_draft(UUID, TEXT, TEXT, TEXT, TEXT, UUID) TO service_role;
GRANT EXECUTE ON FUNCTION public.create_draft_version(UUID, TEXT, TEXT, TEXT, TEXT, UUID) TO service_role;
GRANT EXECUTE ON FUNCTION public.pop_pending_interaction(BIGINT) TO service_role;
