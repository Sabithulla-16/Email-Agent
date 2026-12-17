-- Drop old 5-argument overloads of transition_draft and create_draft_version
-- so PostgREST (PGRST203) unambiguously resolves the 6-argument tenant-scoped RPCs.

DROP FUNCTION IF EXISTS public.transition_draft(UUID, TEXT, TEXT, TEXT, TEXT);
DROP FUNCTION IF EXISTS public.create_draft_version(UUID, TEXT, TEXT, TEXT, TEXT);
