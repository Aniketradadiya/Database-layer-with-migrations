# Task 03 — Database Layer with Migrations

A Project & Task Tracker REST API built with **Python**, **Flask**, **Pydantic**, and **SQLite**, featuring a versioned SQL migration engine, strict **parameterised queries only**, an idempotent seed script, and a one-command full database rebuild workflow.

## Key Requirements Checklist

- **Real database + schema managed with migrations**:
  - All tables, foreign keys, `CHECK` constraints, and indexes are defined in numbered `.up.sql` / `.down.sql` files inside `migrations/`.
  - Applied versions and SHA-256 checksums are tracked in `schema_migrations`.
  - The API never creates tables on startup; unmigrated databases return `503` on `/health`.
- **Parameterised queries only**:
  - Every query in `src/repositories/` and `src/db/seed.py` uses SQLite `?` placeholders (`conn.execute(sql, params)`).
  - Dynamic filters and partial updates validate column names against explicit allowlists.
- **Seed script for sample data**:
  - `python manage.py seed` populates realistic users, projects, tasks, tags, and comments inside a transaction.
- **Rebuild from scratch**:
  - `python manage.py rebuild` removes any existing database file, applies all migrations from `001` onward, and seeds sample data.

## Project Structure

```text
├── manage.py                         # CLI: migrate, rollback, status, seed, rebuild, runserver
├── requirements.txt
├── .env.example
├── migrations/
│   ├── 001_create_users_and_projects.up.sql
│   ├── 001_create_users_and_projects.down.sql
│   ├── 002_create_tasks_and_comments.up.sql
│   ├── 002_create_tasks_and_comments.down.sql
│   ├── 003_create_tags_and_indexes.up.sql
│   └── 003_create_tags_and_indexes.down.sql
├── src/
│   ├── app.py                        # Flask API application factory
│   ├── config.py                     # Environment configuration
│   ├── schemas.py                    # Pydantic request validation schemas
│   ├── db/
│   │   ├── connection.py             # SQLite connection (PRAGMA foreign_keys = ON) & transactions
│   │   ├── migrator.py               # Migration discovery, checksum validation, up/down runner
│   │   └── seed.py                   # Parameterised sample data seeder
│   └── repositories/
│       ├── exceptions.py
│       ├── users_repo.py
│       ├── projects_repo.py
│       └── tasks_repo.py
└── tests/
    ├── test_migrations_and_seed.py
    └── test_api_and_security.py
```

## Quick Start

### 1. Install Dependencies

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Rebuild the Database from Scratch

```bash
python manage.py rebuild
```

Other database commands:

```bash
python manage.py status              # Check applied vs pending migrations
python manage.py migrate             # Apply pending .up.sql migrations
python manage.py rollback --steps 1  # Roll back the latest migration using .down.sql
python manage.py seed                # Seed sample data (use --force to reset & re-seed)
```

### 3. Start the API Server

```bash
python manage.py runserver
```

The API listens on `http://127.0.0.1:5000` by default.

## API Endpoints

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/health` | Check DB connection & migration readiness |
| `GET` | `/api/users` | List all users |
| `POST` | `/api/users` | Create a user (`name`, `email`, `role`) |
| `GET` | `/api/users/<id>` | Get user by ID |
| `GET` | `/api/projects` | List projects (filter by `status`, `owner_id`) |
| `POST` | `/api/projects` | Create a project |
| `GET` | `/api/projects/<id>` | Get project details & task count |
| `PATCH` | `/api/projects/<id>` | Update project fields |
| `DELETE` | `/api/projects/<id>` | Delete project (cascades to tasks/comments) |
| `GET` | `/api/tasks` | List tasks (`project_id`, `assignee_id`, `status`, `priority`, `tag`, `search`, `sort_by`, `order`, `limit`, `offset`) |
| `POST` | `/api/tasks` | Create a task |
| `GET` | `/api/tasks/<id>` | Get task details with tags |
| `PATCH` | `/api/tasks/<id>` | Update task fields |
| `DELETE` | `/api/tasks/<id>` | Delete a task |
| `POST` | `/api/tasks/<id>/tags` | Assign or create+assign a tag on a task |
| `GET` | `/api/tasks/<id>/comments` | List comments on a task |
| `POST` | `/api/tasks/<id>/comments` | Add a comment to a task |

## Running Tests

```bash
python -m unittest discover -s tests -v
```
