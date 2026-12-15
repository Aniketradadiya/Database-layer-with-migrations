"""Schema migration engine driven by versioned SQL migration files."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from src.db.connection import get_db_connection, transaction

UP_FILE_PATTERN = re.compile(r"^(\d+)_([a-zA-Z0-9_]+)\.up\.sql$")

CREATE_MIGRATIONS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
"""


class MigrationError(RuntimeError):
    """Raised when migration files are invalid, tampered, or fail to apply."""


@dataclass(frozen=True)
class MigrationPair:
    """Represents a versioned up/down SQL migration pair on disk."""

    version: int
    name: str
    up_path: Path
    down_path: Path
    checksum: str


@dataclass(frozen=True)
class MigrationStatus:
    """Status snapshot for a single migration version."""

    version: int
    name: str
    applied: bool
    applied_at: str | None


def _compute_checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _split_sql_statements(sql: str) -> list[str]:
    """Split a SQL script into individual statements using sqlite3 parser rules."""
    statements: list[str] = []
    buffer = ""
    for line in sql.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            cleaned = _strip_leading_comments(buffer).strip()
            if cleaned:
                statements.append(buffer.strip())
            buffer = ""
    leftover = _strip_leading_comments(buffer).strip()
    if leftover:
        raise MigrationError(f"Incomplete SQL statement at end of migration: {leftover[:80]}")
    return statements


def _strip_leading_comments(sql: str) -> str:
    """Remove SQL line comments and whitespace to check whether code remains."""
    lines = []
    for line in sql.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        lines.append(line)
    return "\n".join(lines)


def discover_migrations(migrations_dir: Path) -> list[MigrationPair]:
    """Discover and validate ordered *.up.sql / *.down.sql migration pairs."""
    if not migrations_dir.exists():
        raise MigrationError(f"Migrations directory does not exist: {migrations_dir}")

    pairs: list[MigrationPair] = []
    seen_versions: set[int] = set()

    for entry in sorted(migrations_dir.iterdir()):
        if not entry.is_file():
            continue
        match = UP_FILE_PATTERN.match(entry.name)
        if not match:
            continue

        version = int(match.group(1))
        name = match.group(2)
        if version in seen_versions:
            raise MigrationError(f"Duplicate migration version found: {version:03d}")
        seen_versions.add(version)

        down_path = migrations_dir / f"{match.group(1)}_{name}.down.sql"
        if not down_path.exists():
            raise MigrationError(f"Missing rollback file for migration {entry.name}: {down_path.name}")

        pairs.append(
            MigrationPair(
                version=version,
                name=name,
                up_path=entry,
                down_path=down_path,
                checksum=_compute_checksum(entry),
            )
        )

    pairs.sort(key=lambda item: item.version)
    return pairs


def _ensure_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute(CREATE_MIGRATIONS_TABLE_SQL)
    conn.commit()


def _get_applied_rows(conn: sqlite3.Connection) -> dict[int, sqlite3.Row]:
    rows = conn.execute(
        "SELECT version, name, checksum, applied_at FROM schema_migrations ORDER BY version ASC;"
    ).fetchall()
    return {int(row["version"]): row for row in rows}


def apply_migrations(database_path: Path, migrations_dir: Path) -> list[MigrationPair]:
    """Apply all pending migrations in ascending version order."""
    migrations = discover_migrations(migrations_dir)
    applied_now: list[MigrationPair] = []

    with get_db_connection(database_path) as conn:
        _ensure_migrations_table(conn)
        applied_rows = _get_applied_rows(conn)

        for migration in migrations:
            existing = applied_rows.get(migration.version)
            if existing is not None:
                if existing["checksum"] != migration.checksum:
                    raise MigrationError(
                        f"Checksum mismatch for already-applied migration "
                        f"{migration.version:03d}_{migration.name}. "
                        f"Expected {existing['checksum']}, found {migration.checksum}."
                    )
                continue

            statements = _split_sql_statements(migration.up_path.read_text(encoding="utf-8"))
            with transaction(conn):
                for stmt in statements:
                    conn.execute(stmt)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, checksum) VALUES (?, ?, ?);",
                    (migration.version, migration.name, migration.checksum),
                )
            applied_now.append(migration)

    return applied_now


def rollback_migrations(
    database_path: Path, migrations_dir: Path, steps: int = 1
) -> list[MigrationPair]:
    """Roll back the most recently applied N migrations using their .down.sql scripts."""
    if steps < 1:
        raise ValueError("steps must be >= 1")

    migrations_by_version = {m.version: m for m in discover_migrations(migrations_dir)}
    rolled_back: list[MigrationPair] = []

    with get_db_connection(database_path) as conn:
        _ensure_migrations_table(conn)
        rows = conn.execute(
            "SELECT version, name FROM schema_migrations ORDER BY version DESC LIMIT ?;",
            (steps,),
        ).fetchall()

        for row in rows:
            version = int(row["version"])
            migration = migrations_by_version.get(version)
            if migration is None:
                raise MigrationError(
                    f"Cannot roll back migration {version:03d}_{row['name']}: files not found on disk."
                )
            statements = _split_sql_statements(migration.down_path.read_text(encoding="utf-8"))
            with transaction(conn):
                for stmt in statements:
                    conn.execute(stmt)
                conn.execute(
                    "DELETE FROM schema_migrations WHERE version = ?;",
                    (version,),
                )
            rolled_back.append(migration)

    return rolled_back


def get_migration_status(database_path: Path, migrations_dir: Path) -> list[MigrationStatus]:
    """Return applied/pending status for every discovered migration."""
    migrations = discover_migrations(migrations_dir)
    if not database_path.exists():
        return [
            MigrationStatus(version=m.version, name=m.name, applied=False, applied_at=None)
            for m in migrations
        ]

    with get_db_connection(database_path) as conn:
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?;",
            ("schema_migrations",),
        ).fetchone()
        if table_exists is None:
            applied_rows: dict[int, sqlite3.Row] = {}
        else:
            applied_rows = _get_applied_rows(conn)

    statuses: list[MigrationStatus] = []
    for m in migrations:
        row = applied_rows.get(m.version)
        statuses.append(
            MigrationStatus(
                version=m.version,
                name=m.name,
                applied=row is not None,
                applied_at=str(row["applied_at"]) if row is not None else None,
            )
        )
    return statuses


def verify_schema_ready(database_path: Path, migrations_dir: Path) -> tuple[bool, int, int]:
    """Check whether database exists and all discovered migrations have been applied."""
    statuses = get_migration_status(database_path, migrations_dir)
    total = len(statuses)
    applied = sum(1 for item in statuses if item.applied)
    return (total > 0 and applied == total), applied, total


def drop_database_files(database_path: Path) -> None:
    """Remove the SQLite database file and any WAL/SHM sidecar files."""
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{database_path}{suffix}")
        if candidate.exists():
            candidate.unlink()
