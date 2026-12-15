"""User repository using parameterised SQLite queries exclusively."""

from __future__ import annotations

import sqlite3
from typing import Any

from src.repositories.exceptions import ConflictError, NotFoundError


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def list_users(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return all users ordered by id."""
    rows = conn.execute(
        "SELECT id, name, email, role, created_at FROM users ORDER BY id ASC;"
    ).fetchall()
    return [_row_to_dict(row) for row in rows]


def get_user_by_id(conn: sqlite3.Connection, user_id: int) -> dict[str, Any]:
    """Fetch a single user by primary key or raise NotFoundError."""
    row = conn.execute(
        "SELECT id, name, email, role, created_at FROM users WHERE id = ?;",
        (user_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"User {user_id} not found.")
    return _row_to_dict(row)


def create_user(
    conn: sqlite3.Connection, *, name: str, email: str, role: str = "member"
) -> dict[str, Any]:
    """Insert a new user with parameterised placeholders."""
    try:
        cursor = conn.execute(
            "INSERT INTO users (name, email, role) VALUES (?, ?, ?);",
            (name, email, role),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise ConflictError(f"Could not create user: {exc}") from exc

    return get_user_by_id(conn, int(cursor.lastrowid))
