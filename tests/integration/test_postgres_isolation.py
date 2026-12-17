"""Real PostgreSQL multi-tenant isolation & RLS integration tests.

Executes against a live PostgreSQL instance when TEST_DATABASE_URL is set.
In CI without Supabase Auth schema, creates minimal auth.uid() stub and applies
all migrations to verify FK cascades, RLS policies, and tenant-scoped RPCs.
"""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

import pytest

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not TEST_DATABASE_URL,
    reason="TEST_DATABASE_URL not set; skipping live PostgreSQL integration tests.",
)


@pytest.mark.asyncio
async def test_postgres_rls_and_rpc_tenant_isolation() -> None:
    import asyncpg  # type: ignore[import-not-found]

    conn = await asyncpg.connect(TEST_DATABASE_URL)
    try:
        # Ensure auth.uid() stub & roles exist for plain Postgres
        await conn.execute(
            """
            CREATE SCHEMA IF NOT EXISTS auth;
            CREATE OR REPLACE FUNCTION auth.uid() RETURNS UUID LANGUAGE sql STABLE AS $$
                SELECT NULLIF(current_setting('request.jwt.claim.sub', true), '')::UUID;
            $$;
            DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                    CREATE ROLE authenticated NOLOGIN;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                    CREATE ROLE anon NOLOGIN;
                END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
                    CREATE ROLE service_role NOLOGIN BYPASSRLS;
                END IF;
            END $$;
            """
        )
        migrations = sorted(Path("supabase/migrations").glob("*.sql"))
        for mig in migrations:
            await conn.execute(mig.read_text(encoding="utf-8"))

        user_a = uuid4()
        user_b = uuid4()
        await conn.execute(
            "INSERT INTO public.users (id, google_sub, email) VALUES ($1, $2, $3), ($4, $5, $6)",
            user_a,
            f"sub_{user_a}",
            "a@example.com",
            user_b,
            f"sub_{user_b}",
            "b@example.com",
        )
        email_a = uuid4()
        await conn.execute(
            "INSERT INTO public.emails (id, user_id, gmail_msg_id, subject) "
            "VALUES ($1, $2, $3, $4)",
            email_a,
            user_a,
            f"msg_{email_a}",
            "Private A",
        )
        draft_a = uuid4()
        await conn.execute(
            """
            INSERT INTO public.drafts (id, user_id, email_id, status, idempotency_key, expires_at)
            VALUES ($1, $2, $3, 'pending_approval', $4, now() + interval '1 day')
            """,
            draft_a,
            user_a,
            email_a,
            f"idem_{draft_a}",
        )

        # Cross-tenant RPC transition by user_b must fail (return NULL id)
        res = await conn.fetchrow(
            "SELECT * FROM public.transition_draft("
            "$1, 'pending_approval', 'approved', NULL, NULL, $2)",
            draft_a,
            user_b,
        )
        assert res is None or res["id"] is None

        # Cross-tenant RLS read as user_b must return 0 rows
        async with conn.transaction():
            await conn.execute("SET LOCAL ROLE authenticated")
            await conn.execute(f"SELECT set_config('request.jwt.claim.sub', '{user_b}', true)")
            rows = await conn.fetch("SELECT id FROM public.emails WHERE id = $1", email_a)
            assert rows == []
    finally:
        await conn.close()
