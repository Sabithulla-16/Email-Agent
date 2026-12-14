"""Migration-backed schema validator for Supabase PostgREST test fakes."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "supabase" / "migrations"

_CREATE_TABLE_RE = re.compile(
    r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:public\.)?(\w+)\s*\(",
    re.IGNORECASE,
)
_ALTER_ADD_COL_RE = re.compile(
    r"ALTER\s+TABLE\s+(?:IF\s+EXISTS\s+)?(?:public\.)?(\w+)\s+"
    r"ADD\s+COLUMN\s+(?:IF\s+NOT\s+EXISTS\s+)?(\w+)\b",
    re.IGNORECASE,
)
_TABLE_CONSTRAINT_PREFIXES = (
    "CONSTRAINT",
    "PRIMARY",
    "UNIQUE",
    "FOREIGN",
    "CHECK",
    "EXCLUDE",
)


def _split_top_level_commas(body: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    for ch in body:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "," and depth == 0:
            parts.append("".join(current).strip())
            current = []
            continue
        current.append(ch)
    tail = "".join(current).strip()
    if tail:
        parts.append(tail)
    return parts


def load_migration_schema(migrations_dir: Path = MIGRATIONS_DIR) -> dict[str, set[str]]:
    """Parse CREATE TABLE and ALTER TABLE ADD COLUMN statements from SQL migrations."""
    schema: dict[str, set[str]] = {}
    for sql_file in sorted(migrations_dir.glob("*.sql")):
        text = sql_file.read_text(encoding="utf-8")
        # Strip single-line SQL comments
        cleaned = "\n".join(line.split("--", 1)[0] for line in text.splitlines())

        for match in _CREATE_TABLE_RE.finditer(cleaned):
            table_name = match.group(1).lower()
            start = match.end()
            depth = 1
            pos = start
            while pos < len(cleaned) and depth > 0:
                if cleaned[pos] == "(":
                    depth += 1
                elif cleaned[pos] == ")":
                    depth -= 1
                pos += 1
            body = cleaned[start : pos - 1]
            cols = schema.setdefault(table_name, set())
            for item in _split_top_level_commas(body):
                token = item.strip().split()
                if not token:
                    continue
                first = token[0].strip('"').upper()
                if first in _TABLE_CONSTRAINT_PREFIXES:
                    continue
                cols.add(token[0].strip('"').lower())

        for match in _ALTER_ADD_COL_RE.finditer(cleaned):
            table_name = match.group(1).lower()
            col_name = match.group(2).strip('"').lower()
            schema.setdefault(table_name, set()).add(col_name)

    return schema


class SchemaCheckedQuery:
    """Fake PostgREST query builder that validates selected columns against migrations."""

    def __init__(
        self,
        table_name: str,
        schema: dict[str, set[str]],
        rows: list[dict[str, Any]] | None = None,
        audit_sink: list[dict[str, Any]] | None = None,
        queried_user_ids: list[str] | None = None,
    ) -> None:
        self.table_name = table_name.lower()
        self.schema = schema
        self.rows = list(rows or [])
        self.audit_sink = audit_sink
        self.queried_user_ids = queried_user_ids
        self._selected_cols: list[str] | None = None
        self._filters: list[tuple[str, Any]] = []
        self._limit: int | None = None
        self._insert_payload: dict[str, Any] | None = None

    def select(self, columns: str = "*") -> SchemaCheckedQuery:
        if self.table_name not in self.schema:
            raise AssertionError(f"Unknown table '{self.table_name}' not in migrations")
        valid_cols = self.schema[self.table_name]
        if columns.strip() != "*":
            requested = [c.strip() for c in columns.split(",") if c.strip()]
            for col in requested:
                # Handle PostgREST relation syntax or aliases if any, otherwise check column
                base_col = col.split("(")[0].split(":")[0].strip().lower()
                if base_col not in valid_cols:
                    raise AssertionError(
                        f"Column '{col}' does not exist on table '{self.table_name}'. "
                        f"Valid columns: {sorted(valid_cols)}"
                    )
            self._selected_cols = requested
        return self

    def eq(self, col: str, val: Any) -> SchemaCheckedQuery:
        if col == "user_id" and self.queried_user_ids is not None:
            self.queried_user_ids.append(str(val))
        self._filters.append((col, val))
        return self

    def order(self, *_a: Any, **_kw: Any) -> SchemaCheckedQuery:
        return self

    def limit(self, n: int) -> SchemaCheckedQuery:
        self._limit = n
        return self

    def insert(self, payload: dict[str, Any]) -> SchemaCheckedQuery:
        self._insert_payload = payload
        return self

    async def execute(self) -> SimpleNamespace:
        if self._insert_payload is not None:
            if self.audit_sink is not None:
                self.audit_sink.append(self._insert_payload)
            return SimpleNamespace(data=[self._insert_payload])

        matched = []
        for row in self.rows:
            if all(str(row.get(k)) == str(v) for k, v in self._filters):
                if self._selected_cols is not None:
                    matched.append({c: row.get(c) for c in self._selected_cols})
                else:
                    matched.append(dict(row))
        if self._limit is not None:
            matched = matched[: self._limit]
        return SimpleNamespace(data=matched)


class SchemaCheckedClient:
    """Fake async Supabase client backed by migration schema validation."""

    def __init__(self, table_data: dict[str, list[dict[str, Any]]] | None = None) -> None:
        self.schema = load_migration_schema()
        self.table_data = table_data or {}
        self.audit_rows: list[dict[str, Any]] = []
        self.queried_user_ids: list[str] = []

    def table(self, name: str) -> SchemaCheckedQuery:
        return SchemaCheckedQuery(
            table_name=name,
            schema=self.schema,
            rows=self.table_data.get(name, []),
            audit_sink=self.audit_rows,
            queried_user_ids=self.queried_user_ids,
        )
