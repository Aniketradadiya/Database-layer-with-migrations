"""Flask REST API application factory backed by the migrated SQLite database."""

from __future__ import annotations

import sqlite3
from typing import TypeVar

from flask import Flask, g, jsonify, request
from pydantic import BaseModel, ValidationError
from werkzeug.exceptions import BadRequest

from src.config import Settings
from src.db.connection import create_connection
from src.db.migrator import verify_schema_ready
from src.repositories import projects_repo, tasks_repo, users_repo
from src.repositories.exceptions import ConflictError, NotFoundError
from src.schemas import (
    AssignTagRequest,
    CreateCommentRequest,
    CreateProjectRequest,
    CreateTaskRequest,
    CreateUserRequest,
    UpdateProjectRequest,
    UpdateTaskRequest,
)

SchemaT = TypeVar("SchemaT", bound=BaseModel)


def _parse_json(schema_cls: type[SchemaT]) -> SchemaT:
    payload = request.get_json(silent=False)
    if not isinstance(payload, dict):
        raise BadRequest("Request body must be a JSON object.")
    return schema_cls.model_validate(payload)


def _parse_int_arg(name: str, *, default: int | None = None) -> int | None:
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise BadRequest(f"Query parameter '{name}' must be an integer.") from exc


def create_app(settings: Settings | None = None) -> Flask:
    """Create and configure the Flask API application."""
    cfg = settings or Settings.from_env()
    app = Flask(__name__)
    app.config["SETTINGS"] = cfg

    def get_conn() -> sqlite3.Connection:
        if "db_conn" not in g:
            if not cfg.database_path.exists():
                raise sqlite3.OperationalError(
                    "Database file does not exist. Run 'python manage.py rebuild' first."
                )
            g.db_conn = create_connection(cfg.database_path)
        return g.db_conn

    @app.teardown_appcontext
    def close_conn(_exc: BaseException | None) -> None:
        conn = g.pop("db_conn", None)
        if conn is not None:
            conn.close()

    @app.errorhandler(ValidationError)
    def handle_pydantic_error(err: ValidationError):
        return jsonify({"error": "validation_error", "details": err.errors()}), 422

    @app.errorhandler(BadRequest)
    def handle_bad_request(err: BadRequest):
        return jsonify({"error": "bad_request", "message": err.description}), 400

    @app.errorhandler(NotFoundError)
    def handle_not_found(err: NotFoundError):
        return jsonify({"error": "not_found", "message": str(err)}), 404

    @app.errorhandler(ConflictError)
    def handle_conflict(err: ConflictError):
        return jsonify({"error": "conflict", "message": str(err)}), 409

    @app.errorhandler(sqlite3.OperationalError)
    def handle_db_operational_error(err: sqlite3.OperationalError):
        return (
            jsonify(
                {
                    "error": "database_not_ready",
                    "message": (
                        f"Database error ({err}). Ensure migrations have been applied "
                        "using 'python manage.py migrate' or 'python manage.py rebuild'."
                    ),
                }
            ),
            503,
        )

    @app.get("/health")
    def health():
        ready, applied, total = verify_schema_ready(cfg.database_path, cfg.migrations_dir)
        status_code = 200 if ready else 503
        return (
            jsonify(
                {
                    "status": "ok" if ready else "unmigrated",
                    "schema_ready": ready,
                    "migrations_applied": applied,
                    "migrations_total": total,
                    "database_path": str(cfg.database_path),
                }
            ),
            status_code,
        )

    # --- Users ---
    @app.get("/api/users")
    def list_users_endpoint():
        return jsonify({"items": users_repo.list_users(get_conn())})

    @app.post("/api/users")
    def create_user_endpoint():
        body = _parse_json(CreateUserRequest)
        user = users_repo.create_user(
            get_conn(), name=body.name, email=body.email, role=body.role
        )
        return jsonify(user), 201

    @app.get("/api/users/<int:user_id>")
    def get_user_endpoint(user_id: int):
        return jsonify(users_repo.get_user_by_id(get_conn(), user_id))

    # --- Projects ---
    @app.get("/api/projects")
    def list_projects_endpoint():
        status = request.args.get("status") or None
        owner_id = _parse_int_arg("owner_id")
        items = projects_repo.list_projects(get_conn(), status=status, owner_id=owner_id)
        return jsonify({"items": items})

    @app.post("/api/projects")
    def create_project_endpoint():
        body = _parse_json(CreateProjectRequest)
        project = projects_repo.create_project(
            get_conn(),
            name=body.name,
            description=body.description,
            owner_id=body.owner_id,
            status=body.status,
        )
        return jsonify(project), 201

    @app.get("/api/projects/<int:project_id>")
    def get_project_endpoint(project_id: int):
        return jsonify(projects_repo.get_project_by_id(get_conn(), project_id))

    @app.patch("/api/projects/<int:project_id>")
    def update_project_endpoint(project_id: int):
        body = _parse_json(UpdateProjectRequest)
        updates = body.model_dump(exclude_unset=True)
        return jsonify(projects_repo.update_project(get_conn(), project_id, updates))

    @app.delete("/api/projects/<int:project_id>")
    def delete_project_endpoint(project_id: int):
        projects_repo.delete_project(get_conn(), project_id)
        return "", 204

    # --- Tasks ---
    @app.get("/api/tasks")
    def list_tasks_endpoint():
        limit = _parse_int_arg("limit", default=50)
        offset = _parse_int_arg("offset", default=0)
        if limit is None or limit < 1 or limit > 100:
            raise BadRequest("Query parameter 'limit' must be between 1 and 100.")
        if offset is None or offset < 0:
            raise BadRequest("Query parameter 'offset' must be >= 0.")

        result = tasks_repo.list_tasks(
            get_conn(),
            project_id=_parse_int_arg("project_id"),
            assignee_id=_parse_int_arg("assignee_id"),
            status=request.args.get("status") or None,
            priority=request.args.get("priority") or None,
            tag=request.args.get("tag") or None,
            search=request.args.get("search") or None,
            sort_by=request.args.get("sort_by", "id"),
            order=request.args.get("order", "asc"),
            limit=limit,
            offset=offset,
        )
        return jsonify(result)

    @app.post("/api/tasks")
    def create_task_endpoint():
        body = _parse_json(CreateTaskRequest)
        task = tasks_repo.create_task(
            get_conn(),
            project_id=body.project_id,
            assignee_id=body.assignee_id,
            title=body.title,
            description=body.description,
            status=body.status,
            priority=body.priority,
            due_date=body.due_date,
        )
        return jsonify(task), 201

    @app.get("/api/tasks/<int:task_id>")
    def get_task_endpoint(task_id: int):
        return jsonify(tasks_repo.get_task_by_id(get_conn(), task_id))

    @app.patch("/api/tasks/<int:task_id>")
    def update_task_endpoint(task_id: int):
        body = _parse_json(UpdateTaskRequest)
        updates = body.model_dump(exclude_unset=True)
        return jsonify(tasks_repo.update_task(get_conn(), task_id, updates))

    @app.delete("/api/tasks/<int:task_id>")
    def delete_task_endpoint(task_id: int):
        tasks_repo.delete_task(get_conn(), task_id)
        return "", 204

    @app.post("/api/tasks/<int:task_id>/tags")
    def assign_tag_endpoint(task_id: int):
        body = _parse_json(AssignTagRequest)
        task = tasks_repo.assign_tag_to_task(
            get_conn(), task_id, name=body.name, color=body.color
        )
        return jsonify(task), 200

    @app.get("/api/tasks/<int:task_id>/comments")
    def list_comments_endpoint(task_id: int):
        return jsonify({"items": tasks_repo.list_comments(get_conn(), task_id)})

    @app.post("/api/tasks/<int:task_id>/comments")
    def add_comment_endpoint(task_id: int):
        body = _parse_json(CreateCommentRequest)
        comment = tasks_repo.add_comment(
            get_conn(), task_id=task_id, author_id=body.author_id, body=body.body
        )
        return jsonify(comment), 201

    return app


if __name__ == "__main__":
    cfg = Settings.from_env()
    create_app(cfg).run(host=cfg.host, port=cfg.port, debug=cfg.debug)
