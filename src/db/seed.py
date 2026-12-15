"""Idempotent database seed script using parameterised SQL queries only."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from src.db.connection import get_db_connection, transaction
from src.db.migrator import verify_schema_ready


@dataclass(frozen=True)
class SeedResult:
    """Summary counts inserted by the seed run."""

    users_inserted: int
    projects_inserted: int
    tasks_inserted: int
    tags_inserted: int
    comments_inserted: int
    skipped_already_seeded: bool = False


SAMPLE_USERS = [
    ("Aarav Patel", "aarav@upstart.local", "admin"),
    ("Meera Shah", "meera@upstart.local", "manager"),
    ("Rohan Verma", "rohan@upstart.local", "member"),
    ("Priya Nair", "priya@upstart.local", "member"),
]

SAMPLE_PROJECTS = [
    (
        "Customer Onboarding Portal",
        "Self-serve onboarding workflow and checklist for new B2B clients.",
        "meera@upstart.local",
        "active",
    ),
    (
        "Billing & Invoicing API",
        "Automated monthly invoice generation and payment status webhooks.",
        "aarav@upstart.local",
        "active",
    ),
    (
        "Internal Analytics Dashboard",
        "Weekly retention and cohort reporting pipelines.",
        "meera@upstart.local",
        "planning",
    ),
]

SAMPLE_TAGS = [
    ("backend", "#3b82f6"),
    ("database", "#10b981"),
    ("security", "#ef4444"),
    ("api", "#8b5cf6"),
    ("docs", "#f59e0b"),
]

SAMPLE_TASKS = [
    {
        "project_name": "Customer Onboarding Portal",
        "assignee_email": "rohan@upstart.local",
        "title": "Design schema migrations for onboarding steps",
        "description": "Create versioned SQL migrations for user and project tables.",
        "status": "done",
        "priority": "high",
        "due_date": "2026-02-04",
        "tags": ["database", "backend"],
    },
    {
        "project_name": "Customer Onboarding Portal",
        "assignee_email": "priya@upstart.local",
        "title": "Enforce parameterised queries in repositories",
        "description": "Audit all database queries to verify ? placeholders are used everywhere.",
        "status": "in_review",
        "priority": "urgent",
        "due_date": "2026-02-04",
        "tags": ["security", "database"],
    },
    {
        "project_name": "Billing & Invoicing API",
        "assignee_email": "rohan@upstart.local",
        "title": "Implement REST endpoints for project tasks",
        "description": "Add CRUD endpoints with request validation and filtering.",
        "status": "in_progress",
        "priority": "high",
        "due_date": "2026-02-10",
        "tags": ["api", "backend"],
    },
    {
        "project_name": "Billing & Invoicing API",
        "assignee_email": "priya@upstart.local",
        "title": "Document database rebuild workflow",
        "description": "Add step-by-step instructions to rebuild and seed from scratch.",
        "status": "todo",
        "priority": "medium",
        "due_date": "2026-02-12",
        "tags": ["docs"],
    },
    {
        "project_name": "Internal Analytics Dashboard",
        "assignee_email": None,
        "title": "Benchmark task filtering queries with indexes",
        "description": "Verify query plans use idx_tasks_project_id and idx_tasks_status.",
        "status": "todo",
        "priority": "low",
        "due_date": "2026-02-20",
        "tags": ["database"],
    },
]

SAMPLE_COMMENTS = [
    (
        "Design schema migrations for onboarding steps",
        "aarav@upstart.local",
        "Confirmed rollback scripts cleanly drop indexes and tables in reverse order.",
    ),
    (
        "Enforce parameterised queries in repositories",
        "meera@upstart.local",
        "Verified SQL injection payloads are treated strictly as literal text.",
    ),
]


def seed_database(database_path: Path, migrations_dir: Path, *, force: bool = False) -> SeedResult:
    """Populate sample records into an already-migrated database."""
    ready, applied, total = verify_schema_ready(database_path, migrations_dir)
    if not ready:
        raise RuntimeError(
            f"Database schema is not up to date ({applied}/{total} migrations applied). "
            "Run migrations before seeding."
        )

    with get_db_connection(database_path) as conn:
        existing_users = int(conn.execute("SELECT COUNT(*) FROM users;").fetchone()[0])
        if existing_users > 0 and not force:
            return SeedResult(0, 0, 0, 0, 0, skipped_already_seeded=True)

        with transaction(conn):
            if force:
                conn.execute("DELETE FROM task_comments;")
                conn.execute("DELETE FROM task_tags;")
                conn.execute("DELETE FROM tasks;")
                conn.execute("DELETE FROM tags;")
                conn.execute("DELETE FROM projects;")
                conn.execute("DELETE FROM users;")

            user_ids: dict[str, int] = {}
            for name, email, role in SAMPLE_USERS:
                cursor = conn.execute(
                    "INSERT INTO users (name, email, role) VALUES (?, ?, ?);",
                    (name, email, role),
                )
                user_ids[email] = int(cursor.lastrowid)

            project_ids: dict[str, int] = {}
            for name, description, owner_email, status in SAMPLE_PROJECTS:
                cursor = conn.execute(
                    "INSERT INTO projects (name, description, owner_id, status) VALUES (?, ?, ?, ?);",
                    (name, description, user_ids[owner_email], status),
                )
                project_ids[name] = int(cursor.lastrowid)

            tag_ids: dict[str, int] = {}
            for name, color in SAMPLE_TAGS:
                cursor = conn.execute(
                    "INSERT INTO tags (name, color) VALUES (?, ?);",
                    (name, color),
                )
                tag_ids[name] = int(cursor.lastrowid)

            task_ids: dict[str, int] = {}
            for item in SAMPLE_TASKS:
                assignee_id = (
                    user_ids[item["assignee_email"]] if item["assignee_email"] is not None else None
                )
                cursor = conn.execute(
                    "INSERT INTO tasks "
                    "(project_id, assignee_id, title, description, status, priority, due_date) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?);",
                    (
                        project_ids[item["project_name"]],
                        assignee_id,
                        item["title"],
                        item["description"],
                        item["status"],
                        item["priority"],
                        item["due_date"],
                    ),
                )
                task_id = int(cursor.lastrowid)
                task_ids[item["title"]] = task_id

                for tag_name in item["tags"]:
                    conn.execute(
                        "INSERT INTO task_tags (task_id, tag_id) VALUES (?, ?);",
                        (task_id, tag_ids[tag_name]),
                    )

            for task_title, author_email, body in SAMPLE_COMMENTS:
                conn.execute(
                    "INSERT INTO task_comments (task_id, author_id, body) VALUES (?, ?, ?);",
                    (task_ids[task_title], user_ids[author_email], body),
                )

        return SeedResult(
            users_inserted=len(SAMPLE_USERS),
            projects_inserted=len(SAMPLE_PROJECTS),
            tasks_inserted=len(SAMPLE_TASKS),
            tags_inserted=len(SAMPLE_TAGS),
            comments_inserted=len(SAMPLE_COMMENTS),
        )
