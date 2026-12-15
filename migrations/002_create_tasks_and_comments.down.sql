-- Rollback Migration 002: Drop task_comments and tasks tables

DROP INDEX IF EXISTS idx_task_comments_task_id;
DROP INDEX IF EXISTS idx_tasks_status;
DROP INDEX IF EXISTS idx_tasks_assignee_id;
DROP INDEX IF EXISTS idx_tasks_project_id;
DROP TABLE IF EXISTS task_comments;
DROP TABLE IF EXISTS tasks;
