# Token Vault Key Rotation & Recovery

## Overview

Email-Agent encrypts sensitive credentials (Google OAuth refresh tokens, personal Groq API keys, and PII fields) using **AES-256-GCM** with versioned keys (`enc:v<version>:<base64(nonce + ciphertext + tag)>`).

Blind indexes (e.g., contact email lookup hashes) use **HMAC-SHA256** keyed by `TOKEN_INDEX_KEY` (falling back to the active encryption key only if `TOKEN_INDEX_KEY` is unset).

## Separating Encryption Key Rotation from Blind Indexes

Always configure `TOKEN_INDEX_KEY` independently from `TOKEN_ENCRYPTION_KEY` in staging and production (minimum 32 bytes, high entropy). This ensures rotating `TOKEN_ENCRYPTION_KEY` does not invalidate existing blind-index hashes in `contacts`.

## Zero-Downtime Encryption Key Rotation Procedure

1. Generate a new 32-byte key:
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(24)[:32])"
   ```
2. Move the current `TOKEN_ENCRYPTION_KEY` into `TOKEN_SECONDARY_KEYS`:
   - Suppose current `TOKEN_KEY_VERSION=1` and `TOKEN_ENCRYPTION_KEY=<old_key>`.
   - Set `TOKEN_SECONDARY_KEYS={"1": "<old_key>"}`.
   - Set `TOKEN_ENCRYPTION_KEY=<new_key>` and `TOKEN_KEY_VERSION=2`.
3. Deploy both API and Worker services with the updated environment variables.
   - New writes encrypt with version `2`.
   - Existing `enc:v1:...` records and `oauth_tokens.key_version = 1` continue to decrypt seamlessly using `TOKEN_SECONDARY_KEYS`.
4. After re-encrypting legacy records to version `2` (or after all `v1` records have been rotated/expired), remove version `1` from `TOKEN_SECONDARY_KEYS`.

## Recovery

- **Tampered / invalid ciphertext:** `TokenVault` fails closed with `TokenVaultError` (`InvalidTag` / length / key version checks).
- **Missing key version:** Decryption raises `TokenVaultError` immediately without falling back to plaintext.
- **Lost primary key:** Restore `TOKEN_ENCRYPTION_KEY` / `TOKEN_SECONDARY_KEYS` from your secrets manager; encrypted records cannot be recovered without the corresponding key version.
