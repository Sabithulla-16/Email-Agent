"""Validate Supabase migration ordering and basic safety invariants."""

from __future__ import annotations

import re
import sys
from pathlib import Path

MIGRATION_NAME_RE = re.compile(r"^(\d{14})_[a-z0-9_]+\.sql$")
CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)",
    re.IGNORECASE,
)
ENABLE_RLS_RE = re.compile(
    r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:public\.)?([a-zA-Z0-9_]+)\s+ENABLE\s+ROW\s+LEVEL\s+SECURITY",
    re.IGNORECASE,
)


def main() -> int:
    migrations_dir = Path("supabase/migrations")
    if not migrations_dir.is_dir():
        print("ERROR: supabase/migrations directory not found", file=sys.stderr)
        return 1

    files = sorted(p for p in migrations_dir.iterdir() if p.is_file() and p.suffix == ".sql")
    if not files:
        print("ERROR: no migration files found", file=sys.stderr)
        return 1

    seen_timestamps: set[str] = set()
    created_tables: set[str] = set()
    rls_enabled_tables: set[str] = set()

    for path in files:
        match = MIGRATION_NAME_RE.match(path.name)
        if not match:
            print(
                f"ERROR: invalid migration filename '{path.name}' "
                "(expected YYYYMMDDHHMMSS_description.sql)",
                file=sys.stderr,
            )
            return 1
        ts = match.group(1)
        if ts in seen_timestamps:
            print(f"ERROR: duplicate migration timestamp {ts} in {path.name}", file=sys.stderr)
            return 1
        seen_timestamps.add(ts)

        sql = path.read_text(encoding="utf-8")
        if not sql.strip():
            print(f"ERROR: empty migration file {path.name}", file=sys.stderr)
            return 1

        for table in CREATE_TABLE_RE.findall(sql):
            created_tables.add(table.lower())
        for table in ENABLE_RLS_RE.findall(sql):
            rls_enabled_tables.add(table.lower())

    missing_rls = sorted(created_tables - rls_enabled_tables)
    if missing_rls:
        print(
            f"ERROR: tables missing ENABLE ROW LEVEL SECURITY: {', '.join(missing_rls)}",
            file=sys.stderr,
        )
        return 1

    print(f"OK: {len(files)} migrations verified, {len(created_tables)} tables have RLS enabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
