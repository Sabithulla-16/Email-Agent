# ⚡ Email Agent

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/downloads/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Pydantic v2](https://img.shields.io/badge/Pydantic-v2.10+-E92063.svg?logo=pydantic&logoColor=white)](https://docs.pydantic.dev/)
[![Groq Cloud](https://img.shields.io/badge/Groq-gpt--oss--120b%20%7C%20qwen3.8--27b-F55036.svg)](https://groq.com/)
[![Supabase](https://img.shields.io/badge/Supabase-Postgres%20%2B%20RLS-3ECF8E.svg?logo=supabase&logoColor=white)](https://supabase.com/)
[![Telegram Bot](https://img.shields.io/badge/Telegram-@valtryemailbot-26A5E4.svg?logo=telegram&logoColor=white)](https://t.me/valtryemailbot)
[![Tests](https://img.shields.io/badge/Tests-196%20Passed-brightgreen.svg)]()
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

An autonomous, production-hardened AI email assistant. It continuously syncs Gmail inboxes, generates executive daily digests, analyzes message intent using Groq LLMs, drafts contextual replies in your personal voice, and delivers an interactive experience via **[Telegram (@valtryemailbot)](https://t.me/valtryemailbot)** and a REST API.

> 🤖 **Try the Bot:** **[Open @valtryemailbot on Telegram](https://t.me/valtryemailbot)** and send `/start` to connect your Gmail account.

> 🔒 **CRITICAL INVARIANT:** Email Agent **NEVER auto-sends AI-generated reply drafts**. All AI reply drafts require explicit human approval via the Telegram bot or web dashboard before being dispatched through the Gmail API. (User-initiated `/schedule` messages and one-click `/unsubscribe` requests send automatically when explicitly triggered by the user and are recorded in `audit_log`.)

---

## 📑 Table of Contents

- [Architecture Overview](#-architecture-overview)
- [Key Features](#-key-features)
- [LLM Engine & Fallback Strategy](#-llm-engine--fallback-strategy)
- [Telegram Bot Experience](#-telegram-bot-experience)
- [Security, Privacy & Compliance](#-security-privacy--compliance)
- [Local Development Setup](#-local-development-setup)
- [Production Deployment (Render)](#-production-deployment-render)
- [API Endpoints Reference](#-api-endpoints-reference)
- [Testing & Quality Assurance](#-testing--quality-assurance)
- [Documentation](#-documentation)
- [License](#-license)

---

## 🏛️ Architecture Overview

```
       +-------------------------------------------------------+
       |                     Google Cloud                      |
       |     Gmail API (Sync & Send)  |  OAuth 2.0 PKCE Flow   |
       +---------------------------+---------------------------+
                                   ^
                                   | (asyncio.to_thread / HTTPS)
                                   v
+-------------------------------------------------------------------------+
|                           Email Agent Backend                           |
|                                                                         |
|  +--------------------+   +---------------------+   +----------------+  |
|  | FastAPI REST API   |   | ARQ Worker (Redis)  |   | Telegram Bot   |  |
|  | - OAuth PKCE flow  |   | - 5-min Scheduler   |   | - Webhook mode |  |
|  | - 3-Tier RateLimit |   | - Atomic Digest Slot|   | - Private-Only |  |
|  | - Trusted-Proxy IP |   | - Paginated Sync    |   | - Token CBs    |  |
|  | - GDPR Export/Del  |   | - Daily Retention   |   | - Whisper STT  |  |
|  +---------+----------+   +----------+----------+   +-------+--------+  |
|            |                         |                      |           |
|            +-------------------------+----------------------+           |
|                                      |                                  |
|                                      v                                  |
|                      +-------------------------------+                  |
|                      | Tenant-Scoped Repositories    |                  |
|                      |  - Query-level user_id filter |                  |
|                      |  - SSRF-Safe Fetcher          |                  |
|                      +---------------+---------------+                  |
+--------------------------------------|----------------------------------+
                                       |
                   +-------------------+-------------------+
                   |                                       |
                   v                                       v
    +-------------------------------+       +-------------------------------+
    |       Supabase Postgres       |       |          Groq Cloud           |
    | - RLS Enabled (23 Tables)     |       | - openai/gpt-oss-120b         |
    | - AES-256-GCM Token Vault     |       | - openai/gpt-oss-20b          |
    | - pgvector HNSW Index         |       | - qwen/qwen3.8-27b (Fallback) |
    | - Atomic CAS Transitions      |       | - whisper-large-v3-turbo (STT)|
    +-------------------------------+       +-------------------------------+
```

---

## ✨ Key Features

1. **Paginated Gmail Sync:**
   - Initial lookback sync paginates across all pages up to `SYNC_DAILY_CAP` with bounded concurrency (`asyncio.Semaphore(5)`), paired with incremental `history.list` synchronization.
   - Synchronous Google API SDK calls wrapped safely in `asyncio.to_thread` with discovery caching enabled.
   - MIME parser, HTML-to-text converter, quote and signature stripper, and attachment metadata extraction.
   - OTP and 2FA verification code pre-filtering protects sensitive authentication tokens from reaching LLMs.

2. **Executive Daily Digest:**
   - Synthesizes received emails into a clean executive summary per email, delivered at your scheduled local time (accounting for IANA timezone & DST) using atomic digest-slot claiming to prevent duplicates.
   - Triggerable on-demand anytime via `/digest`.

3. **Contextual Reply Drafting & Reply-To Safety:**
   - Detects when an email needs a reply and drafts contextual responses in your voice.
   - **Reply-To Domain Guard:** Defaults to the original sender and honors `Reply-To` only when its domain matches the sender's domain; otherwise displays the real destination address and mismatch warning on the approval UI.
   - Tone presets (*Shorter*, *Formal*, *Friendly*, *Direct*) and revision via text or Telegram voice notes.

4. **Grounded Inbox Q&A (`/ask`) & Archive Search (`/find`):**
   - Queries the 50 most recent synced emails (bulk-fetching cached summaries); citations are validated against those emails after generation (note: the answer body itself is not independently verified). Archive search (`/find` / `/search`) is a keyword scan over the 100 most recent emails.

5. **Productivity & Safety Automations:**
   - **Rules Engine:** Multi-stage trust ladder (`suggest`, `act_notify`, `auto`) validated strictly at the API boundary.
   - **Scheduled Emails (`/schedule`):** User-composed encrypted outbound emails dispatched at the scheduled time with `email_sent` audit logging.
   - **One-Click Unsubscribe (`/unsubscribe`):** Executes `List-Unsubscribe` via an SSRF-hardened fetcher (`safe_fetch` with DNS-rebinding pinning and per-hop redirect checks) or `mailto:` fallback.
   - **Meeting, Commitment & Risk Extractors:** Calendar links, commitment radar (`/radar`), bills/travel extraction, and static phishing indicator alerts.

---

## 🤖 LLM Engine & Fallback Strategy

The application uses Groq's inference engine with automatic fallback routing and configurable retries (`GROQ_MAX_RETRIES`):

| Capability | Primary Model | Fallback Models |
| :--- | :--- | :--- |
| **Email Analysis & Classification** | `openai/gpt-oss-120b` | `qwen/qwen3.8-27b` $\to$ `openai/gpt-oss-20b` |
| **Contextual Reply Drafting** | `openai/gpt-oss-20b` | `qwen/qwen3.8-27b` |
| **Grounded Inbox Q&A** | `openai/gpt-oss-120b` | `qwen/qwen3.8-27b` $\to$ `openai/gpt-oss-20b` |
| **Daily Digest Summaries** | `openai/gpt-oss-120b` | `qwen/qwen3.8-27b` $\to$ `openai/gpt-oss-20b` |
| **Voice Note Transcription** | `whisper-large-v3-turbo` | — |

- **Prompt Injection Defense:** Strict `<untrusted_email_content>` boundaries isolate untrusted email text from system instructions.

---

## 📱 Telegram Bot Experience

**Direct Bot Link:** **[https://t.me/valtryemailbot](https://t.me/valtryemailbot)** (`@valtryemailbot`)

```
User: /start
Bot:  👋 Welcome back!
      Your Telegram is linked to your Gmail account.

      Quick Actions:
      • /pending — Review drafts awaiting approval
      • /sync — Pull new emails immediately
      • /digest — Generate your daily digest
      • /urgent — View urgent unread emails
      • /help — View all commands
```

### Supported Commands (Private Chats Only)
- `/start` — Onboarding (*Connect Gmail* button for new users, or status overview for connected users).
- `/setkey <gsk_...>` — Store your encrypted personal Groq API key (the message is deleted immediately).
- `/pending` — Review pending drafts with 1-click inline buttons showing the real destination address (`✓ Approve & Send`, `✎ Revise`, `✕ Reject`, tone presets).
- `/create <to> <notes>` & `/schedule` — Draft an email or schedule a future send (sends automatically at the scheduled time).
- `/manage` — Edit, reschedule, or cancel pending scheduled emails.
- `/sync`, `/digest`, `/urgent` — Manual sync, executive digest, and high-priority unread filter.
- `/ask <question>` & `/find <keyword>` — Grounded Q&A and encrypted archive search.
- `/radar`, `/followups`, `/unsubscribe` — Commitment tracker and one-click newsletter purge.
- `/snooze <hours>`, `/mute`, `/settings` — Notification and quiet-hours controls.
- `/disconnect` & `/deleteaccount` — Unlink Telegram or permanently delete your account (with confirmation).

---

## 🛡️ Security, Privacy & Compliance

1. **Encrypted Token & Field Vault (`TokenVault`):**
   - OAuth tokens and sensitive email fields are encrypted at rest with **AES-256-GCM** (unique 12-byte IV per record, versioned keys via `TOKEN_KEY_VERSION`).
   - Decryption fails closed on malformed `enc:v*` payloads; blind indexes survive key rotation via `TOKEN_INDEX_KEY` or multi-version candidate matching.
2. **Edge Hardening & Fail-Closed Rate Limiting:**
   - Uvicorn proxy-header trust is disabled; client IPs are resolved strictly against `TRUSTED_PROXY_IPS`.
   - 3-tier fail-closed rate limiting (atomic Redis Lua `INCR`+`EXPIRE` -> thread-safe in-process fallback -> fail-closed 429 denial) keyed by authenticated `user_id` with coarse IP guards.
   - Standard security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, CSP on HTML, and HSTS in production/HTTPS).
   - Telegram webhook verifies `X-Telegram-Bot-Api-Secret-Token` in constant time (`hmac.compare_digest`, 401 on invalid/missing) and rejects all non-private chats.
3. **Tenant Isolation & Supabase RLS:**
   - All 23 tables enforce RLS (default deny for `anon`/`authenticated`).
   - Repository queries filter by `user_id` inside the SQL/PostgREST query with post-fetch ownership checks as defense in depth.
4. **GDPR Rights & Automated Retention:**
   - **Export (`GET /api/v1/account/export`):** Returns decrypted caller-only data (rate-limited 1/hour, 5 MiB cap, excludes secrets/tokens).
   - **Deletion (`DELETE /api/v1/account`):** Sets a user tombstone first, revokes Google OAuth tokens, purges Redis keys, deletes all user rows, and records a PII-free `audit_log` entry.
   - **Daily Retention (`retention_cron_job`):** Runs daily at `03:00 UTC` via ARQ to encrypt-prune email bodies older than 30 days (`pruned=true`) and purge expired sessions/tokens.

---

## 🚀 Local Development Setup

### Prerequisites
- Python 3.12+
- [`uv`](https://github.com/astral-sh/uv) (`0.6.16`)
- Redis 7+
- Supabase project credentials
- Google Cloud OAuth credentials (scopes: `openid`, `userinfo.email`, `userinfo.profile`, `gmail.modify`, `gmail.send`)
- Groq Cloud API key
- Telegram Bot token from [@BotFather](https://t.me/BotFather)

### 1. Installation
```bash
git clone https://github.com/Sabithulla-16/Email-Agent.git
cd Email-Agent

# Install locked runtime + dev dependencies
uv sync --frozen --extra dev
```

### 2. Environment Configuration
Copy `.env.example` to `.env` and populate your keys:
```bash
cp .env.example .env
```

### 3. Run Database Migrations
Apply all migrations in `supabase/migrations/` in order via `supabase db push` or the Supabase SQL Editor:
- `20261124000000_initial_schema.sql`
- `20261124000001_rls_policies.sql`
- `20261125000000_ist_digest_and_security.sql`
- `20261125000001_scheduled_emails.sql`
- `20261214000000_retention_pruned_flag.sql`

### 4. Start Services
```bash
# Terminal 1: Start Redis
docker run -d -p 6379:6379 redis:7.4-alpine redis-server --maxmemory 256mb --maxmemory-policy noeviction

# Terminal 2: Start API Server
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 3: Start ARQ Background Worker
uv run arq app.queue.worker.WorkerSettings
```

---

## ☁️ Production Deployment (Render)

This repository includes [render.yaml](render.yaml) (production) and [render.staging.yaml](render.staging.yaml) (staging).

### Option 1: Blueprint (Recommended)
1. In the [Render Dashboard](https://dashboard.render.com), click **New +** > **Blueprint** and select `Email-Agent`.
2. Render provisions **`email-agent-api`**, **`email-agent-worker`**, and **`email-agent-redis`** (`noeviction`).
3. **Before first boot**, set `ENVIRONMENT=production` and all required secrets (`>= 32` characters): `APP_SECRET_KEY`, `TOKEN_ENCRYPTION_KEY` (32 bytes), `SUPABASE_SECRET_KEY`, `GROQ_API_KEY`, `TELEGRAM_WEBHOOK_SECRET`, `CRON_SECRET`, `METRICS_TOKEN` (if `METRICS_ENABLED=true`), plus `TRUSTED_PROXY_IPS`, `CORS_ORIGINS`, `FRONTEND_BASE_URL`, `PUBLIC_BASE_URL`, and Google/Telegram credentials.
4. `ENABLE_IN_PROCESS_SCHEDULER` is set to `"false"` in the blueprints so only the ARQ worker runs scheduled jobs.

### Option 2: Single Web Service (No Worker)
- Deploy the Web Service alone with `ENVIRONMENT=production` and `ENABLE_IN_PROCESS_SCHEDULER=true` (never enable both the in-process scheduler and the ARQ worker simultaneously).
- Alternatively, trigger `POST /api/v1/cron/trigger` externally with the `X-Cron-Secret` header.

---

## 📡 API Endpoints Reference

| Method | Endpoint | Description | Auth Required |
| :--- | :--- | :--- | :--- |
| `GET` | `/healthz` | Liveness probe (always 200) | No |
| `GET` | `/readyz` | Readiness probe (Supabase & Redis; 503 if down) | No |
| `GET` | `/metrics` | Prometheus metrics (when `METRICS_ENABLED=true`) | Bearer `METRICS_TOKEN` |
| `POST` | `/api/v1/cron/trigger` | External cron trigger | Yes (`CRON_SECRET`) |
| `GET` | `/api/v1/auth/google/start` | Initiates Google OAuth 2.0 PKCE flow | No |
| `GET` | `/api/v1/auth/google/callback` | Handles Google OAuth callback & session | No |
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
| `POST` | `/api/v1/telegram/webhook` | Telegram Bot webhook receiver | Secret Header (401) |
| `GET` | `/api/v1/features/qa` | Inbox Q&A with grounded email citations | Yes |
| `GET` | `/api/v1/features/rules` | Lists automated inbox rules | Yes |
| `POST` | `/api/v1/features/rules` | Creates an automation rule | Yes + CSRF |
| `GET` | `/api/v1/features/smart-actions/{id}` | Extracts meetings & calendar URLs | Yes |
| `GET` | `/api/v1/features/extractors/{id}` | Extracts bills, travel, and phishing warnings | Yes |

---

## 🧪 Testing & Quality Assurance

```bash
# Verify lockfile is in sync
uv lock --check

# Lint & format check
uv run ruff check .
uv run ruff format --check .

# Strict static type checking
uv run mypy app/

# Run full test suite (196 tests)
uv run pytest

# Dependency vulnerability audit
uv run pip-audit --desc on
```

---

## 📚 Documentation

- [Architecture Overview](docs/ARCHITECTURE.md)
- [GDPR & Compliance](docs/COMPLIANCE.md)
- [Operations & Runbook](docs/RUNBOOK.md)
- [Backup & Disaster Recovery](docs/BACKUP_DR.md)
- [Architecture Decisions](docs/DECISIONS.md)
- [Security Architecture](docs/SECURITY.md)
- [Remediation Status](docs/REMEDIATION_STATUS.md)

---

## 📄 License

This project is licensed under the [MIT License](LICENSE).
