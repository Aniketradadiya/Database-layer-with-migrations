-- Rollback Migration 003: Drop task_tags and tags tables

DROP INDEX IF EXISTS idx_task_tags_tag_id;
DROP TABLE IF EXISTS task_tags;
DROP TABLE IF EXISTS tags;
