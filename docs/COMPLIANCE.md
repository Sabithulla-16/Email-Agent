# GDPR & Compliance Documentation

This document describes only the data processing, retention, and privacy controls implemented in Email Agent.

## 1. Data Inventory & Retention

| Data Category | Storage | Protection | Deletion / Retention |
| --- | --- | --- | --- |
| User profile (`email`, `name`, `timezone`) | Supabase Postgres (`users`) | Encrypted transport (HTTPS); access restricted via Service Role on backend | Deleted on `DELETE /api/v1/account` or `/deleteaccount` |
| Google OAuth refresh token | Supabase Postgres (`oauth_tokens`) | Encrypted at rest with **AES-256-GCM** (`TokenVault`) | Revoked via Google OAuth revoke endpoint & deleted on account deletion |
| Google OAuth access token | Redis (`gmail_access_token:{user_id}`) | Encrypted with `TokenVault`; short TTL (`<= 1 hour`) | Expires automatically |
| Synced email metadata & body | Supabase Postgres (`emails`) | Redacted before LLM calls (`redactor.py`); daily ARQ retention cron (`retention_cron_job`) encrypt-prunes bodies >30 days (`pruned=true`) | Deleted on account deletion or daily retention cleanup |
| Drafts & draft versions | Supabase Postgres (`drafts`, `draft_versions`) | Requires explicit user approval before sending | Deleted on account deletion |
| Personal Groq API key (BYOK) | Supabase Postgres (`users.prefs`) | Encrypted at rest with **AES-256-GCM** (`enc:v1:...`) | Removed via `/removekey` or account deletion |
| Audit log (`audit_log`) | Supabase Postgres (`audit_log`) | Stores only `user_id`, `action`, `entity`, `entity_id`, `ts`, and non-PII `meta` | `user_id` set to `NULL` on user deletion (`ON DELETE SET NULL`) |

## 2. Sub-Processors

| Sub-Processor | Purpose | Data Shared |
| --- | --- | --- |
| **Google Workspace (Gmail API)** | OAuth authentication, inbox sync, sending user-approved replies | OAuth tokens; email messages fetched/sent |
| **Groq** | LLM inference for email triage, summaries, Q&A, and draft generation | Sender name/email, subject, timestamp, and **redacted** email body (`redact_sensitive_data`) |
| **Supabase** | Primary Postgres database & pgvector storage | Encrypted tokens, synced emails, drafts, rules, audit logs |
| **Telegram** | Bot interface for digests, notifications, and draft approvals | Telegram `chat_id`, summaries, draft previews |
| **Render** | API and background worker hosting + managed Redis | In-transit request processing & short-lived Redis cache/queue state |
| **Sentry** (optional) | Error tracking (`send_default_pii=False`) | Stack traces scrubbed via `sentry_before_send` (emails, bodies, tokens, auth headers removed) |

## 3. Data Subject Rights (Implemented)

- **Right of Access / Portability:** `GET /api/v1/account/export` returns a decrypted JSON export of the authenticated caller's own profile, emails (up to 500 most recent, capped at 5 MiB), drafts, rules, and Telegram links—excluding OAuth tokens, session hashes, callback tokens, and BYOK API keys—rate-limited to 1 request per hour per user, and logs a PII-free `data_exported` audit event.
- **Right to Erasure:** `DELETE /api/v1/account` (CSRF-protected) and Telegram `/deleteaccount` (with confirmation) revoke the Google OAuth refresh token, delete all user-owned rows, and write a PII-free `account_deleted` audit row.

## 4. Data Processing Addendum (DPA) & DPIA Summary

- **Lawful Basis:** Explicit user consent via Google OAuth 2.0 PKCE and Telegram `/start` linking.
- **Data Minimization:** PII/OTP/card patterns are redacted before Groq inference (`app/services/redactor.py`), and `audit_log` never stores email subjects or bodies.
- **DPIA Risk Mitigations:** AES-256-GCM encryption at rest (`TOKEN_ENCRYPTION_KEY`), human-in-the-loop approval required before any AI-generated reply draft is sent (while user-initiated `/schedule` and `/unsubscribe` sends are explicitly triggered by the user and audited via `email_sent`), per-user rate limits and daily LLM/sync caps, and Sentry PII scrubbing.
