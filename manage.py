"""CLI for managing database migrations, seeding, full rebuilds, and API server."""

from __future__ import annotations

import argparse
import sys

from src.app import create_app
from src.config import Settings
from src.db.migrator import (
    apply_migrations,
    drop_database_files,
    get_migration_status,
    rollback_migrations,
    verify_schema_ready,
)
from src.db.seed import seed_database


def cmd_migrate(settings: Settings) -> int:
    applied = apply_migrations(settings.database_path, settings.migrations_dir)
    if not applied:
        print("No pending migrations. Schema is already up to date.")
        return 0
    for migration in applied:
        print(f"Applied {migration.version:03d}_{migration.name}")
    print(f"Done: {len(applied)} migration(s) applied to {settings.database_path}.")
    return 0


def cmd_rollback(settings: Settings, steps: int) -> int:
    rolled_back = rollback_migrations(settings.database_path, settings.migrations_dir, steps=steps)
    if not rolled_back:
        print("No applied migrations to roll back.")
        return 0
    for migration in rolled_back:
        print(f"Rolled back {migration.version:03d}_{migration.name}")
    return 0


def cmd_status(settings: Settings) -> int:
    statuses = get_migration_status(settings.database_path, settings.migrations_dir)
    print(f"Database: {settings.database_path}")
    for item in statuses:
        state = f"APPLIED ({item.applied_at})" if item.applied else "PENDING"
        print(f"  {item.version:03d}_{item.name:<32} {state}")
    return 0


def cmd_seed(settings: Settings, force: bool) -> int:
    result = seed_database(settings.database_path, settings.migrations_dir, force=force)
    if result.skipped_already_seeded:
        print("Database already contains sample data. Pass --force to re-seed.")
        return 0
    print(
        f"Seeded {result.users_inserted} users, {result.projects_inserted} projects, "
        f"{result.tasks_inserted} tasks, {result.tags_inserted} tags, "
        f"and {result.comments_inserted} comments."
    )
    return 0


def cmd_rebuild(settings: Settings) -> int:
    drop_database_files(settings.database_path)
    print(f"Removed existing database files at {settings.database_path}.")
    cmd_migrate(settings)
    cmd_seed(settings, force=False)
    print("Database rebuild from scratch completed successfully.")
    return 0


def cmd_runserver(settings: Settings) -> int:
    ready, applied, total = verify_schema_ready(settings.database_path, settings.migrations_dir)
    if not ready:
        print(
            f"Error: Database is not ready ({applied}/{total} migrations applied). "
            "Run 'python manage.py rebuild' or 'python manage.py migrate' first.",
            file=sys.stderr,
        )
        return 1
    app = create_app(settings)
    app.run(host=settings.host, port=settings.port, debug=settings.debug)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Manage database migrations, sample seeding, rebuilds, and API server."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("migrate", help="Apply all pending SQL migrations.")

    rollback_parser = subparsers.add_parser("rollback", help="Roll back recent migrations.")
    rollback_parser.add_argument("--steps", type=int, default=1, help="Number of steps to undo.")

    subparsers.add_parser("status", help="Show applied and pending migration status.")

    seed_parser = subparsers.add_parser("seed", help="Populate database with sample data.")
    seed_parser.add_argument(
        "--force",
        action="store_true",
        help="Clear existing rows and re-insert sample data.",
    )

    subparsers.add_parser(
        "rebuild",
        help="Delete database, apply all migrations from scratch, and seed sample data.",
    )
    subparsers.add_parser("runserver", help="Start the Flask API server.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = Settings.from_env()

    if args.command == "migrate":
        return cmd_migrate(settings)
    if args.command == "rollback":
        return cmd_rollback(settings, steps=args.steps)
    if args.command == "status":
        return cmd_status(settings)
    if args.command == "seed":
        return cmd_seed(settings, force=args.force)
    if args.command == "rebuild":
        return cmd_rebuild(settings)
    if args.command == "runserver":
        return cmd_runserver(settings)

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
