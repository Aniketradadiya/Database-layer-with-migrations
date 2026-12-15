"""Task, tag, and comment repository using parameterised SQLite queries exclusively."""

from __future__ import annotations

import sqlite3
from typing import Any

from src.repositories.exceptions import ConflictError, NotFoundError

_UPDATABLE_FIELDS = frozenset(
    {"project_id", "assignee_id", "title", "description", "status", "priority", "due_date"}
)

_ALLOWED_SORT_COLUMNS = {
    "id": "t.id",
    "created_at": "t.created_at",
    "updated_at": "t.updated_at",
    "due_date": "t.due_date",
    "priority": "CASE t.priority WHEN 'urgent' THEN 1 WHEN 'high' THEN 2 WHEN 'medium' THEN 3 ELSE 4 END",
}


def _fetch_tags_for_tasks(
    conn: sqlite3.Connection, task_ids: list[int]
) -> dict[int, list[dict[str, Any]]]:
    if not task_ids:
        return {}
    placeholders = ", ".join("?" for _ in task_ids)
    sql = (
        "SELECT tt.task_id, tg.id, tg.name, tg.color "
        "FROM task_tags tt "
        "JOIN tags tg ON tg.id = tt.tag_id "
        f"WHERE tt.task_id IN ({placeholders}) "
        "ORDER BY tg.name ASC;"
    )
    rows = conn.execute(sql, tuple(task_ids)).fetchall()
    grouped: dict[int, list[dict[str, Any]]] = {tid: [] for tid in task_ids}
    for row in rows:
        grouped[int(row["task_id"])].append(
            {"id": int(row["id"]), "name": row["name"], "color": row["color"]}
        )
    return grouped


def list_tasks(
    conn: sqlite3.Connection,
    *,
    project_id: int | None = None,
    assignee_id: int | None = None,
    status: str | None = None,
    priority: str | None = None,
    tag: str | None = None,
    search: str | None = None,
    sort_by: str = "id",
    order: str = "asc",
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Query tasks with parameterised filtering, sorting, and pagination."""
    clauses: list[str] = []
    params: list[Any] = []
    join_sql = ""

    if project_id is not None:
        clauses.append("t.project_id = ?")
        params.append(project_id)
    if assignee_id is not None:
        clauses.append("t.assignee_id = ?")
        params.append(assignee_id)
    if status is not None:
        clauses.append("t.status = ?")
        params.append(status)
    if priority is not None:
        clauses.append("t.priority = ?")
        params.append(priority)
    if tag is not None:
        join_sql = (
            "JOIN task_tags tt_filter ON tt_filter.task_id = t.id "
            "JOIN tags tg_filter ON tg_filter.id = tt_filter.tag_id "
        )
        clauses.append("tg_filter.name = ?")
        params.append(tag)
    if search is not None and search.strip():
        pattern = f"%{search.strip()}%"
        clauses.append("(t.title LIKE ? OR t.description LIKE ?)")
        params.extend([pattern, pattern])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sort_expr = _ALLOWED_SORT_COLUMNS.get(sort_by, "t.id")
    sort_dir = "DESC" if order.lower() == "desc" else "ASC"

    count_sql = f"SELECT COUNT(DISTINCT t.id) AS total FROM tasks t {join_sql} {where_sql};"
    total = int(conn.execute(count_sql, tuple(params)).fetchone()["total"])

    query_sql = (
        "SELECT DISTINCT t.id, t.project_id, p.name AS project_name, "
        "t.assignee_id, u.name AS assignee_name, t.title, t.description, "
        "t.status, t.priority, t.due_date, t.created_at, t.updated_at "
        "FROM tasks t "
        "JOIN projects p ON p.id = t.project_id "
        "LEFT JOIN users u ON u.id = t.assignee_id "
        f"{join_sql} "
        f"{where_sql} "
        f"ORDER BY {sort_expr} {sort_dir}, t.id ASC "
        "LIMIT ? OFFSET ?;"
    )
    rows = conn.execute(query_sql, tuple(params + [limit, offset])).fetchall()
    items = [dict(row) for row in rows]
    tags_map = _fetch_tags_for_tasks(conn, [int(item["id"]) for item in items])
    for item in items:
        item["tags"] = tags_map.get(int(item["id"]), [])

    return {"items": items, "total": total, "limit": limit, "offset": offset}


def get_task_by_id(conn: sqlite3.Connection, task_id: int) -> dict[str, Any]:
    """Fetch a single task with its tags."""
    row = conn.execute(
        "SELECT t.id, t.project_id, p.name AS project_name, "
        "t.assignee_id, u.name AS assignee_name, t.title, t.description, "
        "t.status, t.priority, t.due_date, t.created_at, t.updated_at "
        "FROM tasks t "
        "JOIN projects p ON p.id = t.project_id "
        "LEFT JOIN users u ON u.id = t.assignee_id "
        "WHERE t.id = ?;",
        (task_id,),
    ).fetchone()
    if row is None:
        raise NotFoundError(f"Task {task_id} not found.")

    task = dict(row)
    task["tags"] = _fetch_tags_for_tasks(conn, [task_id]).get(task_id, [])
    return task


def create_task(
    conn: sqlite3.Connection,
    *,
    project_id: int,
    title: str,
    description: str = "",
    assignee_id: int | None = None,
    status: str = "todo",
    priority: str = "medium",
    due_date: str | None = None,
) -> dict[str, Any]:
    """Insert a task using parameterised placeholders."""
    try:
        cursor = conn.execute(
            "INSERT INTO tasks "
            "(project_id, assignee_id, title, description, status, priority, due_date) "
            "VALUES (?, ?, ?, ?, ?, ?, ?);",
            (project_id, assignee_id, title, description, status, priority, due_date),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise ConflictError(f"Could not create task: {exc}") from exc

    return get_task_by_id(conn, int(cursor.lastrowid))


def update_task(
    conn: sqlite3.Connection, task_id: int, updates: dict[str, Any]
) -> dict[str, Any]:
    """Partially update a task using allowlisted columns and parameterised placeholders."""
    get_task_by_id(conn, task_id)

    assignments: list[str] = []
    params: list[Any] = []
    for key, value in updates.items():
        if key not in _UPDATABLE_FIELDS:
            raise ValueError(f"Field '{key}' is not updatable.")
        assignments.append(f"{key} = ?")
        params.append(value)

    if not assignments:
        return get_task_by_id(conn, task_id)

    assignments.append("updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')")
    params.append(task_id)
    sql = f"UPDATE tasks SET {', '.join(assignments)} WHERE id = ?;"

    try:
        conn.execute(sql, tuple(params))
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise ConflictError(f"Could not update task: {exc}") from exc

    return get_task_by_id(conn, task_id)


def delete_task(conn: sqlite3.Connection, task_id: int) -> None:
    """Delete a task by id."""
    cursor = conn.execute("DELETE FROM tasks WHERE id = ?;", (task_id,))
    if cursor.rowcount == 0:
        conn.rollback()
        raise NotFoundError(f"Task {task_id} not found.")
    conn.commit()


def assign_tag_to_task(
    conn: sqlite3.Connection, task_id: int, *, name: str, color: str = "#6366f1"
) -> dict[str, Any]:
    """Attach a tag (creating it if absent) to a task using parameterised queries."""
    get_task_by_id(conn, task_id)
    normalized = name.strip().lower()

    existing = conn.execute(
        "SELECT id FROM tags WHERE name = ?;",
        (normalized,),
    ).fetchone()
    if existing is None:
        cursor = conn.execute(
            "INSERT INTO tags (name, color) VALUES (?, ?);",
            (normalized, color),
        )
        tag_id = int(cursor.lastrowid)
    else:
        tag_id = int(existing["id"])

    conn.execute(
        "INSERT OR IGNORE INTO task_tags (task_id, tag_id) VALUES (?, ?);",
        (task_id, tag_id),
    )
    conn.commit()
    return get_task_by_id(conn, task_id)


def list_comments(conn: sqlite3.Connection, task_id: int) -> list[dict[str, Any]]:
    """Return all comments for a task ordered chronologically."""
    get_task_by_id(conn, task_id)
    rows = conn.execute(
        "SELECT c.id, c.task_id, c.author_id, u.name AS author_name, c.body, c.created_at "
        "FROM task_comments c "
        "JOIN users u ON u.id = c.author_id "
        "WHERE c.task_id = ? "
        "ORDER BY c.id ASC;",
        (task_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def add_comment(
    conn: sqlite3.Connection, *, task_id: int, author_id: int, body: str
) -> dict[str, Any]:
    """Add a comment to a task using parameterised placeholders."""
    get_task_by_id(conn, task_id)
    try:
        cursor = conn.execute(
            "INSERT INTO task_comments (task_id, author_id, body) VALUES (?, ?, ?);",
            (task_id, author_id, body),
        )
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise ConflictError(f"Could not add comment: {exc}") from exc

    row = conn.execute(
        "SELECT c.id, c.task_id, c.author_id, u.name AS author_name, c.body, c.created_at "
        "FROM task_comments c "
        "JOIN users u ON u.id = c.author_id "
        "WHERE c.id = ?;",
        (int(cursor.lastrowid),),
    ).fetchone()
    return dict(row)
