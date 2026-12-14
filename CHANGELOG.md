# Changelog

All notable changes to Email Agent are documented in this file.

## [1.0.0] - 2026-12-14

### Added
- Public landing (`/`), Privacy Policy (`/privacy`), Terms of Service (`/terms`), and SVG/PNG/ICO brand icons.
- GDPR account export (`GET /api/v1/account/export`), deletion (`DELETE /api/v1/account`), and Telegram `/deleteaccount` with confirmation.
- PII-free `audit_log` tracking for draft approvals, rejections, revisions, manual edits, sends, OAuth connect/disconnect, rules, export, and account deletion.
- Redis-backed per-IP/per-user rate limiting and daily Groq LLM / Gmail sync caps (`429` + `Retry-After`).
- Authenticated Prometheus `/metrics` endpoint (`METRICS_ENABLED`, `METRICS_TOKEN`) labeled by route template.
- Sentry `before_send` PII/token scrubber (`send_default_pii=False`) and HTTP security headers middleware + `GZipMiddleware`.
- Optional Telegram webhook IP allowlist (`TELEGRAM_IP_ALLOWLIST_ENABLED`, log-only mode, trusted-proxy `ipaddress` CIDR validation).
- Automated Supabase migration workflow (`.github/workflows/migrate.yml`), Dependabot, CodeQL, Gitleaks, and `k6` smoke tests.
- Redis memory usage warning (`>= 80%`) and scheduler heartbeat check in `/readyz`.

### Changed
- Bumped project version in `pyproject.toml` to `1.0.0`.
- Forced `prompt_consent=True` on Google OAuth start so re-authentication always issues a fresh `refresh_token`.
- Replaced broad `select("*")` queries in core repositories with explicit column projections to minimize Supabase egress.
