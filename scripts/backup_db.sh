#!/usr/bin/env bash
set -euo pipefail

# Encrypted PostgreSQL backup script for Email-Agent.
# Requires: DATABASE_URL, BACKUP_ENCRYPTION_KEY (32+ chars), pg_dump, openssl.

: "${DATABASE_URL:?DATABASE_URL must be set}"
: "${BACKUP_ENCRYPTION_KEY:?BACKUP_ENCRYPTION_KEY must be set}"

OUT_DIR="${1:-./backups}"
mkdir -p "$OUT_DIR"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
RAW_FILE="$OUT_DIR/email_agent_${STAMP}.sql.gz"
ENC_FILE="${RAW_FILE}.enc"

pg_dump "$DATABASE_URL" --no-owner --no-privileges --format=plain | gzip -9 > "$RAW_FILE"

openssl enc -aes-256-cbc -pbkdf2 -salt \
  -in "$RAW_FILE" \
  -out "$ENC_FILE" \
  -pass env:BACKUP_ENCRYPTION_KEY

rm -f "$RAW_FILE"
sha256sum "$ENC_FILE" > "${ENC_FILE}.sha256"
echo "Encrypted backup created: $ENC_FILE"
