-- Rollback Migration 001: Drop projects and users tables

DROP INDEX IF EXISTS idx_projects_status;
DROP INDEX IF EXISTS idx_projects_owner_id;
DROP TABLE IF EXISTS projects;
DROP TABLE IF EXISTS users;
