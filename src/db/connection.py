"""SQLite connection management with strict foreign-key enforcement."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


def create_connection(database_path: Path) -> sqlite3.Connection:
    """Open a SQLite connection configured with foreign keys and Row mapping."""
    database_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(database_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


@contextmanager
def get_db_connection(database_path: Path) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a connection and ensuring clean close."""
    conn = create_connection(database_path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Execute a block atomically, committing on success or rolling back on error."""
    try:
        conn.execute("BEGIN;")
        yield conn
        conn.commit()
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
