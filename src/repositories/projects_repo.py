"""Project repository using parameterised SQLite queries exclusively."""

from __future__ import annotations

import sqlite3
from typing import Any

from src.repositories.exceptions import ConflictError, NotFoundError

_UPDATABLE_FIELDS = frozenset({"name", "description", "owner_id", "status"})


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return dict(row)


def list_projects(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    owner_id: int | None = None,
) -> list[dict[str, Any]]:
    """List projects with optional parameterised filters."""
    clauses: list[str] = []
    params: list[Any] = []

    if status is not None:
        clauses.append("p.status = ?")
        params.append(status)
    if owner_id is not None:
        clauses.append("p.owner_id = ?")
        params.append(owner_id)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = (
        "SELECT p.id, p.name, p.description, p.owner_id, u.name AS owner_name, "
        "p.status, p.created_at, p.updated_at "
        "FROM projects p "
        "JOIN users u ON u.id = p.owner_id "
        f"{where_sql} "
        "ORDER BY p.id ASC;"
    )
    rows = conn.execute(sql, tuple(params)).fetchall()
    return [_row_to_dict(row) for row in rows]


def get_project_by_id(conn: sqlite3.Connection, project_id: int) -> dict[str, Any]:
    """Fetch a project with owner summary and task count."""
    row = conn.execute(
        "SELECT p.id, p.name, p.description, p.owner_id, u.name AS owner_name, "
        "p.status, p.created_at, p.updated_at, "
        "(SELECT COUNT(*) FROM tasks t WHERE t.project_id = p.id) AS task_count "
        "FROM projects p "
        "JOIN users u ON u.id = p.owner_id "
        "WHERE p.id = ?;",
        (project_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Project {project_id} not found.")
    return _row_to_dict(row)


def create_project(
    conn: sqlite3.Connection,
    *,
    name: str,
    description: str,
    owner_id: int,
    status: str = "active",
) -> dict[str, Any]:
    """Create a project after verifying owner foreign key."""
    try:
        cursor = conn.execute(
            "INSERT INTO projects (name, description, owner_id, status) VALUES (?, ?, ?, ?);",
            (name, description, owner_id, status),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise ConflictError(f"Could not create project: {exc}") from exc

    return get_project_by_id(conn, int(cursor.lastrowid))


def update_project(
    conn: sqlite3.Connection, project_id: int, updates: dict[str, Any]
) -> dict[str, Any]:
    """Partially update a project using allowlisted columns and parameterised values."""
    get_project_by_id(conn, project_id)

    assignments: list[str] = []
    params: list[Any] = []
    for key, value in updates.items():
        if key not in _UPDATABLE_FIELDS:
            raise ValueError(f"Field '{key}' is not updatable.")
        assignments.append(f"{key} = ?")
        params.append(value)

    if not assignments:
        return get_project_by_id(conn, project_id)

    assignments.append("updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')")
    params.append(project_id)
    sql = f"UPDATE projects SET {', '.join(assignments)} WHERE id = ?;"

    try:
        conn.execute(sql, tuple(params))
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise ConflictError(f"Could not update project: {exc}") from exc

    return get_project_by_id(conn, project_id)


def delete_project(conn: sqlite3.Connection, project_id: int) -> None:
    """Delete a project (cascades to tasks and comments)."""
    cursor = conn.execute("DELETE FROM projects WHERE id = ?;", (project_id,))
    if cursor.rowcount == 0:
        conn.rollback()
        raise NotFoundError(f"Project {project_id} not found.")
    conn.commit()
