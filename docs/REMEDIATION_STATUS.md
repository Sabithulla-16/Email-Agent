# Production Remediation Status

Tracks every issue ID from `PRODUCTION_REMEDIATION_PLAN.md` across Phase 1, Phase 2, Phase 3, and Section 5 carry-over items.

| ID | Description | Status | Branch / Commit | Verification |
|---|---|---|---|---|
| HIGH-1 | Data export endpoint broken; returns ciphertext | done | `fix/wp1-data-export` | `tests/test_wp1_export.py` |
| HIGH-2 | Proxy-header trust defeats rate limits and Telegram IP allowlist | done | `fix/wp2-proxy-ratelimit-headers` | `tests/test_wp2_edge_hardening.py` |
| B-Fix1 | Fail-closed rate limiting | done | `fix/wp2-proxy-ratelimit-headers` | `tests/test_wp2_edge_hardening.py` |
| B-Fix2 | Telegram webhook secret & allowed_updates | done | `fix/wp2-proxy-ratelimit-headers` | `tests/test_wp2_edge_hardening.py` |
| B-Fix3 | Permissions-Policy + HSTS behind proxy | done | `fix/wp2-proxy-ratelimit-headers` | `tests/test_wp2_edge_hardening.py` |
| LOW-9 | Rate-limit counters can become permanent | done | `fix/wp2-proxy-ratelimit-headers` | `tests/test_wp2_edge_hardening.py` |
| LOW-10 | Rate limits address-based only | done | `fix/wp2-proxy-ratelimit-headers` | `tests/test_wp2_edge_hardening.py` |
| HIGH-3 | Duplicate schedulers, duplicate digests | done | `fix/wp3-single-scheduler-atomic-digest` | `tests/test_wp3_scheduler.py` |
| MEDIUM-5 | Silent 50-user scheduler ceiling | done | `fix/wp3-single-scheduler-atomic-digest` | `tests/test_wp3_scheduler.py` |
| HIGH-4 | Replies go to unvalidated Reply-To | done | `fix/wp4-reply-to-and-telegram-chat` | `tests/test_wp4_reply_to_and_telegram.py` |
| MEDIUM-8 | Telegram auth by chat ID only; no chat-type check | done | `fix/wp4-reply-to-and-telegram-chat` | `tests/test_wp4_reply_to_and_telegram.py` |
| MEDIUM-2 | Retention never runs automatically | done | `fix/wp5-6-7-retention-config-redis` | `tests/test_wp5_6_7.py` |
| MEDIUM-3 | Retention writes plaintext into encrypted column | done | `fix/wp5-6-7-retention-config-redis` | `tests/test_wp5_6_7.py` |
| MEDIUM-1 | Cron secret falls back to app secret | done | `fix/wp5-6-7-retention-config-redis` | `tests/test_wp5_6_7.py` |
| LOW-1 | Blueprints omit required env vars | done | `fix/wp5-6-7-retention-config-redis` | `tests/test_wp5_6_7.py` |
| B-Fix7 | Hardened startup validation | done | `fix/wp5-6-7-retention-config-redis` | `tests/test_wp5_6_7.py` |
| B-Fix6 | Redis health alerting | done | `fix/wp5-6-7-retention-config-redis` | `tests/test_wp5_6_7.py` |
| B-Fix5 | Dependency audit in CI | done | `fix/wp8-9-supply-chain-ssrf` | `.github/workflows/security-audit.yml` |
| B-Fix8 | Deterministic installs / lockfile check | done | `fix/wp8-9-supply-chain-ssrf` | `tests/test_wp8_9_supply_chain_ssrf.py` |
| LOW-18 | Dependabot PRs | needs-owner | — | Requires GitHub PR merge access |
| B-Fix4 | SSRF audit of all outbound fetches | done | `fix/wp8-9-supply-chain-ssrf` | `tests/test_wp8_9_supply_chain_ssrf.py` |
| MEDIUM-4 | Initial sync never paginates (50-email cap) | done | `fix/wp10-11-sync-pagination-invariant` | `tests/test_wp10_11_sync_and_invariant.py` |
| MEDIUM-6 | "Never auto-sends" claim is false | done | `fix/wp10-11-sync-pagination-invariant` | `tests/test_wp10_11_sync_and_invariant.py` |
| MEDIUM-7 | RLS bypassed by service key; isolation is convention only | done | `fix/wp12-13-isolation-vault` | `tests/test_wp12_13_isolation_vault.py` |
| LOW-12 | Blind indexes break on key rotation | done | `fix/wp12-13-isolation-vault` | `tests/test_wp12_13_isolation_vault.py` |
| LOW-13 | Decryption fails open on malformed input | done | `fix/wp12-13-isolation-vault` | `tests/test_wp12_13_isolation_vault.py` |
| LOW-2..8 | Documentation drift | done | `fix/wp14-15-docs-misc-carryover` | `tests/test_wp14_15.py`, `LICENSE`, `README.md`, `docs/` |
| LOW-11,14..17 | Misc hardening & cleanup | done | `fix/wp14-15-docs-misc-carryover` | `tests/test_wp14_15.py`, zero `select("*")` |
| Sec5-1 | Account deletion tombstone & Redis purge | done | `fix/wp14-15-docs-misc-carryover` | `tests/test_wp14_15.py` |
| Sec5-2 | Narrowest Gmail scopes | done | `fix/wp14-15-docs-misc-carryover` | `tests/test_wp14_15.py` |
| Sec5-3 | Gitleaks secret history scan | needs-owner | `.github/workflows/gitleaks.yml` | Requires GitHub Actions / local gitleaks |
| Sec5-4 | Metrics token constant-time compare | already-satisfied | `app/main.py` | `tests/test_production_readiness.py` |
| Sec5-5 | Migrations in CI (IPv6 pooler note) | done | `fix/wp14-15-docs-misc-carryover` | `.github/workflows/migrate.yml`, `docs/RUNBOOK.md` |
| Sec5-6 | Branch protection & GitHub prod environment | needs-owner | — | Requires GitHub repo admin settings |
| Sec5-7 | Staging smoke test | needs-owner | — | Requires live staging deployment |
