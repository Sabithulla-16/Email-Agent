# Backup & Disaster Recovery Strategy

## 1. Infrastructure Backup Capabilities

> [!NOTE]
> Verify your active **Supabase plan** in the Supabase Dashboard before relying on automated backups or Point-in-Time Recovery (PITR):
> - **Supabase Free Plan:** No automated daily backups or PITR; manual `pg_dump` exports are required before migrations.
> - **Supabase Pro Plan:** Automated daily backups (7-day retention); **PITR** is an optional paid add-on.

- **PostgreSQL (Supabase):** Primary system of record (`users`, `oauth_tokens`, `emails`, `drafts`, `rules`, `audit_log`).
- **Redis (Render Key Value):** Ephemeral cache and ARQ job queue configured with `maxmemoryPolicy: noeviction`. Losing Redis clears cached access tokens (automatically re-refreshed from `oauth_tokens`) and rate-limit counters; in-flight ARQ jobs can be re-triggered by the next scheduler cycle.

## 2. RTO & RPO Targets

| Tier | Supabase Plan | RPO (Max Data Loss) | RTO (Max Recovery Time) |
| --- | --- | --- | --- |
| **Free / Pre-backup** | Manual `pg_dump` | Since last manual `pg_dump` | ~30–60 min (restore dump + redeploy Render) |
| **Pro (Daily Backups)** | Automated Daily | <= 24 hours | ~30 min |
| **Pro + PITR** | Point-in-Time Recovery | <= 5 minutes | ~15–30 min |

## 3. Pre-Migration Backup Checklist (Required)

Before approving the `production` GitHub Environment migration job in `.github/workflows/migrate.yml`:
1. Confirm the `dry-run` job output (`supabase db push --dry-run`) shows only expected DDL changes.
2. **Take a backup first:**
   - On Supabase Pro: verify a recent daily backup or PITR checkpoint exists in the Supabase Dashboard.
   - On Supabase Free: run a manual `pg_dump` snapshot locally before approving the migration.
3. Approve the `production` deployment in GitHub Actions.

## 4. Disaster Recovery Procedure

1. **Database corruption / accidental drop:** Restore from Supabase Dashboard (PITR or daily backup) or `psql` from the latest `pg_dump`.
2. **Render service outage:** Re-deploy from `main` via Render Dashboard or `render.yaml` blueprint; verify `/healthz` and `/readyz` return `200 OK`.
3. **Secret compromise (`APP_SECRET_KEY` or `TOKEN_ENCRYPTION_KEY`):** Rotate keys using `scripts/rotate_vault_keys.py` and re-register `TELEGRAM_WEBHOOK_SECRET`.
