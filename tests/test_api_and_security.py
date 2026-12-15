"""Integration tests for the Flask API, relational integrity, and SQL injection safety."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.app import create_app
from src.config import BASE_DIR, Settings
from src.db.migrator import apply_migrations
from src.db.seed import seed_database


class ApiAndSecurityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = Path(tempfile.mkdtemp(prefix="api_test_"))
        self.db_path = self.temp_dir / "api_test.db"
        self.migrations_dir = BASE_DIR / "migrations"
        self.settings = Settings(
            database_path=self.db_path,
            migrations_dir=self.migrations_dir,
            host="127.0.0.1",
            port=5000,
            debug=False,
        )
        self.app = create_app(self.settings)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _migrate_and_seed(self) -> None:
        apply_migrations(self.db_path, self.migrations_dir)
        seed_database(self.db_path, self.migrations_dir)

    def test_health_reports_503_before_migrations_and_200_after(self) -> None:
        res_before = self.client.get("/health")
        self.assertEqual(res_before.status_code, 503)
        self.assertFalse(res_before.get_json()["schema_ready"])

        # API endpoints must not auto-create tables
        res_tasks = self.client.get("/api/tasks")
        self.assertEqual(res_tasks.status_code, 503)

        self._migrate_and_seed()
        res_after = self.client.get("/health")
        self.assertEqual(res_after.status_code, 200)
        body = res_after.get_json()
        self.assertTrue(body["schema_ready"])
        self.assertEqual(body["migrations_applied"], 3)

    def test_full_crud_and_cascading_deletes(self) -> None:
        self._migrate_and_seed()

        # Create user
        user_res = self.client.post(
            "/api/users",
            json={"name": "Kiran Mehta", "email": "kiran@upstart.local", "role": "member"},
        )
        self.assertEqual(user_res.status_code, 201)
        user_id = user_res.get_json()["id"]

        # Duplicate email rejected with 409
        dup_res = self.client.post(
            "/api/users",
            json={"name": "Kiran Clone", "email": "kiran@upstart.local", "role": "member"},
        )
        self.assertEqual(dup_res.status_code, 409)

        # Create project
        proj_res = self.client.post(
            "/api/projects",
            json={
                "name": "Migration Verification",
                "description": "End-to-end DB task",
                "owner_id": user_id,
                "status": "active",
            },
        )
        self.assertEqual(proj_res.status_code, 201)
        project_id = proj_res.get_json()["id"]

        # Create task
        task_res = self.client.post(
            "/api/tasks",
            json={
                "project_id": project_id,
                "assignee_id": user_id,
                "title": "Verify foreign keys",
                "priority": "urgent",
                "due_date": "2026-02-04",
            },
        )
        self.assertEqual(task_res.status_code, 201)
        task_id = task_res.get_json()["id"]

        # Assign tag & add comment
        tag_res = self.client.post(
            f"/api/tasks/{task_id}/tags",
            json={"name": "Integration", "color": "#22c55e"},
        )
        self.assertEqual(tag_res.status_code, 200)
        self.assertEqual(tag_res.get_json()["tags"][0]["name"], "integration")

        comment_res = self.client.post(
            f"/api/tasks/{task_id}/comments",
            json={"author_id": user_id, "body": "Looks solid!"},
        )
        self.assertEqual(comment_res.status_code, 201)

        # Update task
        patch_res = self.client.patch(
            f"/api/tasks/{task_id}",
            json={"status": "done"},
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.get_json()["status"], "done")

        # Filter by tag
        filtered = self.client.get("/api/tasks?tag=integration")
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.get_json()["total"], 1)

        # Deleting project cascades to tasks and comments
        del_proj = self.client.delete(f"/api/projects/{project_id}")
        self.assertEqual(del_proj.status_code, 204)
        self.assertEqual(self.client.get(f"/api/tasks/{task_id}").status_code, 404)

    def test_parameterised_queries_block_sql_injection(self) -> None:
        self._migrate_and_seed()

        payload = "'; DROP TABLE tasks; --"
        created = self.client.post(
            "/api/tasks",
            json={
                "project_id": 1,
                "title": payload,
                "description": "' OR '1'='1",
                "priority": "high",
            },
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.get_json()["title"], payload)

        # Search with SQL injection string must return 0 unrelated rows (not all rows)
        search_res = self.client.get("/api/tasks?search=' OR '1'='1")
        self.assertEqual(search_res.status_code, 200)
        data = search_res.get_json()
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["items"][0]["title"], payload)

        # Verify tasks table still intact with all seeded + newly created tasks
        all_tasks = self.client.get("/api/tasks")
        self.assertEqual(all_tasks.status_code, 200)
        self.assertEqual(all_tasks.get_json()["total"], 6)
