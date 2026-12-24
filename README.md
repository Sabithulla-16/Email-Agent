<div align="center">

<img src="app/static/logo.svg" alt="Email Agent Logo" width="84" height="84" />

# Email Agent

**Autonomous, human-in-the-loop AI email & calendar assistant for Gmail and Telegram.**

Syncs your Gmail inbox, drafts contextual replies in your voice, delivers executive daily digests & audio briefings, manages Google Calendar events with reminders, and runs securely from **[Telegram (@valtryemailbot)](https://t.me/valtryemailbot)** and a hardened REST API.

[![Release](https://img.shields.io/badge/Release-v1.0.0-111827.svg)](CHANGELOG.md)
[![Telegram Bot](https://img.shields.io/badge/Telegram-@valtryemailbot-26A5E4.svg?logo=telegram&logoColor=white)](https://t.me/valtryemailbot)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Supabase](https://img.shields.io/badge/Supabase-Postgres%20%2B%20RLS-3ECF8E.svg?logo=supabase&logoColor=white)](https://supabase.com/)
[![Groq Cloud](https://img.shields.io/badge/Groq-LLM%20%2B%20Whisper-F55036.svg)](https://groq.com/)
[![Tests](https://img.shields.io/badge/Tests-247%20Collected-22C55E.svg)](#-testing--quality-assurance)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

[**Launch @valtryemailbot**](https://t.me/valtryemailbot) · [**Architecture**](#-system-architecture) · [**Features**](#-key-features) · [**Telegram Commands**](#-telegram-bot-experience) · [**Quick Start**](#-local-development-setup) · [**Deploy on Render**](#-production-deployment-render) · [**Security**](#-security-privacy--compliance)

</div>

---

> **Try it live on Telegram:** Open **[https://t.me/valtryemailbot](https://t.me/valtryemailbot)** (`@valtryemailbot`) and send `/start` to connect your Gmail and Google Calendar account.

> **Core Safety Invariant:** Email Agent **never auto-sends AI-generated reply drafts**. Every AI draft requires explicit human approval (`Approve & Send`) in Telegram or via the API before dispatching through the Gmail API. Only explicitly user-initiated `/schedule` emails and one-click `/unsubscribe` requests send automatically when triggered, and every send is recorded in a PII-free `audit_log`.

---

## Table of Contents

- [Release Highlights (v1.0.0)](#-release-highlights-v100)
- [System Architecture](#-system-architecture)
- [Processing & Approval Flows](#-processing--approval-flows)
- [Key Features](#-key-features)
- [LLM Engine & Fallback Routing](#-llm-engine--fallback-routing)
- [Telegram Bot Experience](#-telegram-bot-experience)
- [Security, Privacy & Compliance](#-security-privacy--compliance)
- [Local Development Setup](#-local-development-setup)
- [Production Deployment (Render)](#-production-deployment-render)
- [API Endpoints Reference](#-api-endpoints-reference)
- [Testing & Quality Assurance](#-testing--quality-assurance)
- [Documentation](#-documentation)
- [Contributing & License](#-contributing--license)

---

## Release Highlights (v1.0.0)

| Area | What's Included |
| :--- | :--- |
| **Telegram-First Assistant** | Live at [**@valtryemailbot**](https://t.me/valtryemailbot) — drafts, digests, audio briefings, calendar, Q&A, radar, unsubscribe, and account controls in private chat |
| **Google Calendar Integration** | Create events with `/event`, inspect schedules with `/calendar`, conflict checks, approval cards, and morning + 30-min reminders |
| **Voice Briefings & STT** | Spoken briefings via `edge-tts` (`/voice`) and voice-note revision/transcription via Groq `whisper-large-v3-turbo` |
| **Reliable Webhook Queue** | Telegram webhooks enqueue onto ARQ/Redis with idempotent `delivery_operations` & `delivery_attempts` tracking |
| **End-to-End Encryption & RLS** | AES-256-GCM field & token vault (`TokenVault`), versioned keys, and Row-Level Security across **27** Supabase Postgres tables |
| **GDPR & Observability** | Account export/deletion, 30-day body retention pruning, PII-free `audit_log`, Sentry scrubbing, and authenticated Prometheus `/metrics` |
| **Automated CI/CD & Quality** | **247** pytest tests, `ruff`, strict `mypy`, `pip-audit`, CodeQL, Gitleaks, Dependabot, and automated Supabase migrations |

See the full release history in [CHANGELOG.md](CHANGELOG.md).

---

## System Architecture

```text
                ┌──────────────────────────────────────────┐
                │              Google Cloud                │
                │  Gmail API  │  Calendar API  │  OAuth2   │
                └────────────────────┬─────────────────────┘
                                     │ HTTPS (asyncio.to_thread)
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                          Email Agent Backend                            │
│                                                                         │
│  ┌──────────────────────┐  ┌───────────────────────┐  ┌──────────────┐  │
│  │   FastAPI REST API   │  │  ARQ Worker (Redis)   │  │ Telegram Bot │  │
│  │  • OAuth 2.0 PKCE    │  │  • Webhook job queue  │  │ • @valtry-   │  │
│  │  • 3-tier rate limit │  │  • 5m inbox scheduler │  │   emailbot   │  │
│  │  • Trusted-proxy IP  │  │  • 2m cal. reminders  │  │ • Private    │  │
│  │  • GDPR export/del   │  │  • 03:00 UTC cleanup  │  │   chats only │  │
│  │  • /metrics & health │  │  • Atomic digest slot │  │ • Token CBs  │  │
│  └──────────┬───────────┘  └───────────┬───────────┘  └──────┬───────┘  │
│             │                          │                     │          │
│             └──────────────────────────┼─────────────────────┘          │
│                                        ▼                                │
│                   ┌──────────────────────────────────┐                  │
│                   │    Tenant-Scoped Repositories    │                  │
│                   │  • Query-level user_id filters   │                  │
│                   │  • AES-256-GCM TokenVault        │                  │
│                   │  • SSRF-safe fetcher (DNS pin)   │                  │
│                   └────────────────┬─────────────────┘                  │
└────────────────────────────────────┼────────────────────────────────────┘
                                     │
                ┌────────────────────┴────────────────────┐
                ▼                                         ▼
 ┌─────────────────────────────┐          ┌──────────────────────────────┐
 │      Supabase Postgres      │          │     AI & Speech Services     │
 │  • 27 tables (RLS enabled)  │          │  • Groq gpt-oss-120b / 20b   │
 │  • Encrypted OAuth tokens   │          │  • Groq qwen3.8-27b fallback │
 │  • pgvector HNSW index      │          │  • Whisper v3-turbo (STT)    │
 │  • Atomic CAS transitions   │          │  • edge-tts audio briefings  │
 └─────────────────────────────┘          └──────────────────────────────┘
```

---

## Processing & Approval Flows

### 1. Email Sync, Analysis & Human-in-the-Loop Approval

```text
 Gmail Inbox ──► Paginated Sync (history.list / Semaphore=5)
                       │
                       ▼
                 MIME Parse + HTML Strip + OTP/2FA Filter
                       │
                       ▼
                 Encrypt at Rest (AES-256-GCM) ──► Supabase
                       │
                       ▼
                 Groq LLM Analysis (untrusted_email_content fence)
                  ├──► Classification & Executive Summary ──► Daily Digest
                  ├──► Commitments & Bills Extraction     ──► /radar & /followups
                  ├──► Calendar Signals & Events          ──► /event Approval Card
                  └──► Reply Draft + Reply-To Guard
                                │
                                ▼
                  ┌─────────────────────────────┐
                  │   Telegram Approval Card    │
                  │  [Approve & Send] [Revise]  │
                  │  [Tone Presets]   [Reject]  │
                  └─────────────┬───────────────┘
                                │ explicit user tap
                                ▼
                     Gmail API Send + audit_log
```

### 2. Reliable Webhook & Scheduled Job Pipeline

```text
 Telegram Update ──► POST /api/v1/telegram/webhook
                           │
                           ├── Constant-time secret check (401 on fail)
                           ├── Private-chat enforcement
                           └── Enqueue onto ARQ / Redis
                                      │
                                      ▼
                     process_telegram_webhook_job
                      (delivery_operations / attempts)
                                      │
            ┌─────────────────────────┼─────────────────────────┐
            ▼                         ▼                         ▼
   scheduler_cron_job    calendar_reminders_cron_job   retention_cron_job
    (every 5 minutes)         (every 2 minutes)        (daily @ 03:00 UTC)
    • Sync & digests          • Morning schedule       • Prune bodies >30d
    • Scheduled sends         • 30m event alerts       • Clean expired rows
```

---

## Key Features

1. **Paginated Gmail Sync & Hygiene**
   - Initial lookback sync paginates up to `SYNC_DAILY_CAP` with bounded concurrency (`asyncio.Semaphore(5)`), paired with incremental `history.list` sync.
   - Blocking Google API calls are wrapped in `asyncio.to_thread` with discovery caching.
   - MIME parser, HTML-to-text converter, quote/signature stripper, attachment metadata extractor, and OTP/2FA pre-filtering so verification codes never reach LLMs.

2. **Executive Daily Digests & Audio Briefings**
   - Summarizes received emails into a clean daily digest at your scheduled local time (IANA timezone & DST-aware) using atomic digest-slot claiming to prevent duplicates.
   - Trigger anytime via `/digest` or generate a spoken audio briefing via `/voice` (powered by `edge-tts`).

3. **Contextual Reply Drafting & Reply-To Guard**
   - Drafts replies in your voice with tone presets (*Shorter*, *Formal*, *Friendly*, *Direct*), custom `/signature`, and revisions via text or Telegram voice notes.
   - **Reply-To Domain Guard:** Defaults to the original sender and honors `Reply-To` only when its domain matches; otherwise displays the actual destination address and mismatch warning on the approval card.

4. **Google Calendar Integration & Reminders**
   - Create calendar events directly from Telegram (`/event <title> | <date/time>`) with natural-language parsing, conflict checking, and approval cards before saving.
   - View upcoming schedules via `/calendar`, `/calendar today`, `/calendar tomorrow`, or `/events`, with automated morning and 30-minute reminders.

5. **Grounded Inbox Q&A (`/ask`) & Search (`/find`)**
   - `/ask` answers questions over your 50 most recent synced emails (bulk-fetching cached summaries) and validates citations against synced records after generation.
   - `/find` runs keyword search across your 100 most recent synced emails.

6. **Productivity & Safety Automations**
   - **Rules Engine:** Multi-stage trust ladder (`suggest`, `act_notify`, `auto`) validated strictly at the API boundary.
   - **Scheduled Emails (`/schedule` & `/manage`):** Encrypted outbound emails dispatched at the scheduled time with `email_sent` audit logging.
   - **One-Click Unsubscribe (`/unsubscribe`):** Executes `List-Unsubscribe` via an SSRF-hardened fetcher (`safe_fetch` with DNS-rebinding pinning and per-hop redirect checks) or `mailto:` fallback.
   - **Commitment Radar (`/radar`), Follow-ups (`/followups`) & Extractors:** Tracks open promises with expiry, bills, travel details, and static phishing indicator warnings.
   - **CSV Export (`/export`):** Download a CSV report of your emails straight from Telegram.

---

## LLM Engine & Fallback Routing

Email Agent uses Groq's inference engine with automatic fallback routing and configurable retries (`GROQ_MAX_RETRIES`), plus optional bring-your-own-key (`/setkey`).

```text
 Classification / Digest / Q&A:
   openai/gpt-oss-120b  ──(fallback)──►  qwen/qwen3.8-27b  ──►  openai/gpt-oss-20b

 Contextual Reply Drafting & Revision:
   openai/gpt-oss-20b   ──(fallback)──►  qwen/qwen3.8-27b

 Voice Input / Output:
   Telegram voice note  ──►  whisper-large-v3-turbo (Groq STT)
   /voice briefing      ──►  edge-tts (audio synthesis)
```

| Capability | Primary Model | Fallback Chain |
| :--- | :--- | :--- |
| **Email Analysis & Classification** | `openai/gpt-oss-120b` | `qwen/qwen3.8-27b` → `openai/gpt-oss-20b` |
| **Grounded Inbox Q&A** | `openai/gpt-oss-120b` | `qwen/qwen3.8-27b` → `openai/gpt-oss-20b` |
| **Daily Digest Summaries** | `openai/gpt-oss-120b` | `qwen/qwen3.8-27b` → `openai/gpt-oss-20b` |
| **Contextual Reply Drafting** | `openai/gpt-oss-20b` | `qwen/qwen3.8-27b` |
| **Voice Note Transcription (STT)** | `whisper-large-v3-turbo` | — |
| **Audio Briefing Synthesis (TTS)** | `edge-tts` | — |

- **Prompt Injection Defense:** Strict `<untrusted_email_content>` boundaries isolate untrusted email bodies from system instructions.

---

## Telegram Bot Experience

**Direct Bot Link:** **[https://t.me/valtryemailbot](https://t.me/valtryemailbot)** (`@valtryemailbot`)

```text
┌──────────────────────────────────────────────────────────┐
│  @valtryemailbot  •  Private Chat Only                   │
├──────────────────────────────────────────────────────────┤
│  You: /start                                             │
│                                                          │
│  Bot: Welcome back!                                      │
│       Your Telegram is linked to your Gmail account.     │
│                                                          │
│       Quick Actions:                                     │
│       • /pending  — Review drafts awaiting approval      │
│       • /sync     — Pull new emails immediately          │
│       • /digest   — Generate your daily digest           │
│       • /calendar — View upcoming events                 │
│       • /help     — View all commands                    │
└──────────────────────────────────────────────────────────┘
```

### Command Reference (Private Chats Only)

| Category | Commands |
| :--- | :--- |
| **Emails, Drafts & Scheduling** | `/pending` · `/create <to> <notes>` · `/schedule` · `/manage` (`/scheduled`) · `/export` |
| **Google Calendar** | `/event <title> \| <date/time>` · `/calendar` · `/calendar today` · `/calendar tomorrow` · `/events` |
| **Inbox Intelligence** | `/ask <question>` · `/find <keyword>` · `/radar` · `/followups` (`/commitments`) · `/urgent` · `/unsubscribe` |
| **Sync, Digests & Voice** | `/sync` · `/digest` · `/voice` (`list`, `on\|off`) |
| **Account & Controls** | `/start` · `/signature <text>` · `/setkey <gsk_...>` · `/mykey` · `/removekey` · `/snooze <hours>` · `/mute` · `/settings` · `/reconnect` · `/disconnect` · `/deleteaccount` · `/cancel` · `/help` |

> Tip: `/setkey` deletes your message immediately after storing your encrypted personal Groq API key, and your BYOK key is preserved across OAuth re-logins.

---

## Security, Privacy & Compliance

1. **Encrypted Token & Field Vault (`TokenVault`)**
   - OAuth tokens and sensitive email fields are encrypted at rest with **AES-256-GCM** (unique 12-byte IV per record, versioned keys via `TOKEN_KEY_VERSION`).
   - Decryption fails closed on malformed `enc:v*` payloads; blind indexes survive key rotation via `TOKEN_INDEX_KEY` or multi-version candidate matching. See [docs/KEY_ROTATION.md](docs/KEY_ROTATION.md).

2. **Edge Hardening & Fail-Closed Rate Limiting**
   - Uvicorn proxy-header trust is disabled; client IPs are resolved strictly against `TRUSTED_PROXY_IPS`.
   - 3-tier fail-closed rate limiting (atomic Redis Lua `INCR`+`EXPIRE` → thread-safe in-process fallback → fail-closed `429` denial) keyed by authenticated `user_id` with coarse IP guards.
   - Standard security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, CSP on HTML, and HSTS in production/HTTPS) plus `GZipMiddleware`.
   - Telegram webhook verifies `X-Telegram-Bot-Api-Secret-Token` in constant time (`hmac.compare_digest`, `401` on invalid/missing) and rejects all non-private chats.

3. **Tenant Isolation & Supabase RLS**
   - All **27** Postgres tables enforce RLS (default deny for `anon`/`authenticated`).
   - Repositories filter by `user_id` inside SQL/PostgREST queries with post-fetch ownership checks as defense in depth.

4. **GDPR Rights & Automated Retention**
   - **Export (`GET /api/v1/account/export`):** Decrypted caller-only JSON export (1/hour, 5 MiB cap, excludes secrets/tokens).
   - **Deletion (`DELETE /api/v1/account`):** Sets user tombstone first, revokes Google OAuth tokens, purges Redis keys, deletes all user rows, and writes a PII-free `audit_log` entry.
   - **Daily Retention (`retention_cron_job`):** Runs daily at `03:00 UTC` via ARQ to prune email bodies older than 30 days (`pruned=true`) and remove expired sessions/tokens.

---

## Local Development Setup

### Prerequisites
- Python **3.12+**
- [`uv`](https://github.com/astral-sh/uv)
- Redis **7+**
- Supabase project credentials
- Google Cloud OAuth 2.0 credentials with scopes:
  - `openid`
  - `https://www.googleapis.com/auth/userinfo.email`
  - `https://www.googleapis.com/auth/userinfo.profile`
  - `https://www.googleapis.com/auth/gmail.modify`
  - `https://www.googleapis.com/auth/gmail.send`
  - `https://www.googleapis.com/auth/calendar.events`
- Groq Cloud API key
- Telegram Bot token from [@BotFather](https://t.me/BotFather)

### 1. Install Dependencies
```bash
git clone https://github.com/Sabithulla-16/Email-Agent.git
cd Email-Agent

uv sync --frozen --extra dev
```

### 2. Configure Environment
```bash
cp .env.example .env
# Populate Supabase, Google OAuth, Groq, Redis, Telegram, and encryption keys
```

### 3. Apply Database Migrations
Apply all migrations in `supabase/migrations/` in order via `supabase db push` or the Supabase SQL Editor:

1. `20261124000000_initial_schema.sql`
2. `20261124000001_rls_policies.sql`
3. `20261125000000_ist_digest_and_security.sql`
4. `20261125000001_scheduled_emails.sql`
5. `20261214000000_retention_pruned_flag.sql`
6. `20261217000000_delivery_operations.sql`
7. `20261217000001_tenant_scoped_rpcs.sql`
8. `20261217000002_drop_legacy_rpc_overloads.sql`
9. `20261218000000_calendar_and_radar_expiry.sql`

### 4. Start Services
```bash
# Terminal 1 — Redis
docker run -d -p 6379:6379 redis:7.4-alpine redis-server --maxmemory 256mb --maxmemory-policy noeviction

# Terminal 2 — FastAPI API Server
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 3 — ARQ Background Worker
uv run arq app.queue.worker.WorkerSettings
```

---

## Production Deployment (Render)

Blueprints are included for both production ([render.yaml](render.yaml)) and staging ([render.staging.yaml](render.staging.yaml)).

### Option 1: Render Blueprint (Recommended)
1. In the [Render Dashboard](https://dashboard.render.com), select **New +** → **Blueprint** and choose `Email-Agent`.
2. Render provisions **`email-agent-api`**, **`email-agent-worker`**, and **`email-agent-redis`** (`noeviction`).
3. Before first boot, set `ENVIRONMENT=production` and required secrets (`>= 32` characters):
   - `APP_SECRET_KEY`, `TOKEN_ENCRYPTION_KEY` (32 bytes), `SUPABASE_SECRET_KEY`, `GROQ_API_KEY`, `TELEGRAM_WEBHOOK_SECRET`, `CRON_SECRET`, `METRICS_TOKEN` (if `METRICS_ENABLED=true`)
   - `TRUSTED_PROXY_IPS`, `CORS_ORIGINS`, `FRONTEND_BASE_URL`, `PUBLIC_BASE_URL`, and Google/Telegram credentials
4. `ENABLE_IN_PROCESS_SCHEDULER` is set to `"false"` in blueprints so only the ARQ worker executes scheduled jobs.

### Option 2: Single Web Service (No Worker)
- Run the Web Service alone with `ENVIRONMENT=production` and `ENABLE_IN_PROCESS_SCHEDULER=true` (**never** enable both the in-process scheduler and the ARQ worker simultaneously).
- Alternatively, trigger `POST /api/v1/cron/trigger` externally with the `X-Cron-Secret` header.

---

## API Endpoints Reference

| Method | Endpoint | Description | Auth Required |
| :--- | :--- | :--- | :--- |
| `GET` | `/` `/privacy` `/terms` | Public landing, Privacy Policy, and Terms of Service | No |
| `GET` | `/healthz` | Liveness probe (always `200`) | No |
| `GET` | `/readyz` | Readiness probe (Supabase, Redis, scheduler heartbeat) | No |
| `GET` | `/metrics` | Prometheus metrics (`METRICS_ENABLED=true`) | Bearer `METRICS_TOKEN` |
| `POST` | `/api/v1/cron/trigger` | External cron trigger | `X-Cron-Secret` |
| `GET` | `/api/v1/auth/google/start` | Initiates Google OAuth 2.0 PKCE flow | No |
| `GET` | `/api/v1/auth/google/callback` | Handles OAuth callback & creates session | No |
| `GET` | `/api/v1/auth/me` | Fetches authenticated user profile | Yes |
| `POST` | `/api/v1/auth/logout` | Revokes user session and clears cookies | Yes + CSRF |
| `GET` | `/api/v1/account/export` | GDPR decrypted JSON export (1/hr, 5 MiB cap) | Yes |
| `DELETE` | `/api/v1/account` | GDPR account deletion & token revocation | Yes + CSRF |
| `POST` | `/api/v1/sync` | Triggers immediate Gmail inbox sync | Yes + CSRF |
| `GET` | `/api/v1/emails` | Lists synced emails (metadata projection) | Yes |
| `GET` | `/api/v1/emails/{id}` | Retrieves full email content and analysis | Yes |
| `GET` | `/api/v1/drafts` | Lists pending and processed reply drafts | Yes |
| `GET` | `/api/v1/drafts/{id}` | Retrieves draft, version history, and destination | Yes |
| `POST` | `/api/v1/drafts/{id}/approve` | **Approves and sends draft via Gmail API** | Yes + CSRF |
| `POST` | `/api/v1/drafts/{id}/reject` | Rejects and archives a draft | Yes + CSRF |
| `POST` | `/api/v1/drafts/{id}/revise` | Revises draft text via Groq LLM | Yes + CSRF |
| `POST` | `/api/v1/drafts/{id}/edit` | Manually overwrites draft content | Yes + CSRF |
| `POST` | `/api/v1/telegram/webhook` | Telegram Bot webhook receiver (enqueues to ARQ) | Secret Header (`401`) |
| `GET` | `/api/v1/features/qa` | Grounded inbox Q&A with email citations | Yes |
| `GET` | `/api/v1/features/rules` | Lists automated inbox rules | Yes |
| `POST` | `/api/v1/features/rules` | Creates an automation rule | Yes + CSRF |
| `GET` | `/api/v1/features/smart-actions/{id}` | Extracts meetings & calendar URLs | Yes |
| `GET` | `/api/v1/features/extractors/{id}` | Extracts bills, travel, and phishing warnings | Yes |

---

## Testing & Quality Assurance

```bash
# Verify lockfile integrity
uv lock --check

# Lint & formatting
uv run ruff check .
uv run ruff format --check .

# Strict static type checking
uv run mypy app/

# Full test suite (247 tests)
uv run pytest

# Dependency vulnerability scan
uv run pip-audit --desc on
```

---

## Documentation

| Document | Purpose |
| :--- | :--- |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design and component boundaries |
| [SECURITY.md](docs/SECURITY.md) | Threat model, encryption, and hardening details |
| [COMPLIANCE.md](docs/COMPLIANCE.md) | GDPR rights, retention, and data handling |
| [GOOGLE_VERIFICATION.md](docs/GOOGLE_VERIFICATION.md) | Google OAuth verification & scope justification |
| [KEY_ROTATION.md](docs/KEY_ROTATION.md) | `TokenVault` key rotation procedures |
| [RUNBOOK.md](docs/RUNBOOK.md) | Operations, monitoring, and incident response |
| [BACKUP_DR.md](docs/BACKUP_DR.md) | Backup and disaster recovery |
| [DECISIONS.md](docs/DECISIONS.md) | Architecture Decision Records (ADRs) |
| [REMEDIATION_STATUS.md](docs/REMEDIATION_STATUS.md) | Security audit & remediation tracking |

---

## Contributing & License

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) for disclosure guidelines.

This project is licensed under the [MIT License](LICENSE).

<div align="center">

**[Start using @valtryemailbot on Telegram](https://t.me/valtryemailbot)**

</div>
