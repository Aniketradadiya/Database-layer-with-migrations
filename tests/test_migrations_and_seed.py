"""Unit and integration tests for SQL migrations, rollbacks, and seeding."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.config import BASE_DIR
from src.db.connection import get_db_connection
from src.db.migrator import (
    MigrationError,
    apply_migrations,
    drop_database_files,
    get_migration_status,
    rollback_migrations,
    verify_schema_ready,
)
from src.db.seed import seed_database


class MigrationAndSeedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="db_layer_test_"))
        self.db_path = self.temp_dir / "test.db"
        self.migrations_dir = self.temp_dir / "migrations"
        shutil.copytree(BASE_DIR / "migrations", self.migrations_dir)

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_migrate_idempotency_and_status(self) -> None:
        ready, applied, total = verify_schema_ready(self.db_path, self.migrations_dir)
        self.assertFalse(ready)
        self.assertEqual(applied, 0)
        self.assertEqual(total, 3)

        first_run = apply_migrations(self.db_path, self.migrations_dir)
        self.assertEqual([m.version for m in first_run], [1, 2, 3])

        ready_after, applied_after, total_after = verify_schema_ready(
            self.db_path, self.migrations_dir
        )
        self.assertTrue(ready_after)
        self.assertEqual(applied_after, 3)
        self.assertEqual(total_after, 3)

        second_run = apply_migrations(self.db_path, self.migrations_dir)
        self.assertEqual(second_run, [])

        statuses = get_migration_status(self.db_path, self.migrations_dir)
        self.assertTrue(all(s.applied for s in statuses))

    def test_checksum_mismatch_raises_error(self) -> None:
        apply_migrations(self.db_path, self.migrations_dir)
        target = self.migrations_dir / "001_create_users_and_projects.up.sql"
        target.write_text(target.read_text(encoding="utf-8") + "\n-- tampered", encoding="utf-8")

        with self.assertRaises(MigrationError):
            apply_migrations(self.db_path, self.migrations_dir)

    def test_rollback_and_reapply(self) -> None:
        apply_migrations(self.db_path, self.migrations_dir)

        rolled = rollback_migrations(self.db_path, self.migrations_dir, steps=1)
        self.assertEqual([m.version for m in rolled], [3])

        with get_db_connection(self.db_path) as conn:
            tags_table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?;",
                ("tags",),
            ).fetchone()
            self.assertIsNone(tags_table)

        reapplied = apply_migrations(self.db_path, self.migrations_dir)
        self.assertEqual([m.version for m in reapplied], [3])

    def test_seed_requires_migrated_schema(self) -> None:
        with self.assertRaises(RuntimeError):
            seed_database(self.db_path, self.migrations_dir)

    def test_rebuild_and_idempotent_seed(self) -> None:
        apply_migrations(self.db_path, self.migrations_dir)
        first = seed_database(self.db_path, self.migrations_dir)
        self.assertFalse(first.skipped_already_seeded)
        self.assertGreater(first.users_inserted, 0)
        self.assertGreater(first.tasks_inserted, 0)

        second = seed_database(self.db_path, self.migrations_dir)
        self.assertTrue(second.skipped_already_seeded)

        # Full rebuild from scratch
        drop_database_files(self.db_path)
        self.assertFalse(self.db_path.exists())
        apply_migrations(self.db_path, self.migrations_dir)
        rebuilt_seed = seed_database(self.db_path, self.migrations_dir)
        self.assertEqual(rebuilt_seed.tasks_inserted, first.tasks_inserted)
