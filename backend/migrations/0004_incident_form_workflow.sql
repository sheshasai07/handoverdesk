-- rebuild-with-child-record-backups
CREATE TABLE incidents_new (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_number TEXT NOT NULL UNIQUE,
  request_id TEXT UNIQUE,
  headline TEXT NOT NULL CHECK (length(trim(headline)) > 0),
  details TEXT NOT NULL CHECK (length(trim(details)) > 0),
  priority INTEGER NOT NULL DEFAULT 2 CHECK (priority IN (1,2,3)),
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','assigned','pending','completed')),
  created_by TEXT NOT NULL REFERENCES users(id),
  owner_user_id TEXT REFERENCES users(id),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  assigned_at TEXT,
  completed_at TEXT,
  version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
  CHECK (
    (status='open' AND owner_user_id IS NULL AND assigned_at IS NULL AND completed_at IS NULL)
    OR (status='assigned' AND owner_user_id IS NOT NULL AND assigned_at IS NOT NULL AND completed_at IS NULL)
    OR (status='pending' AND completed_at IS NULL AND (
      (owner_user_id IS NULL AND assigned_at IS NULL)
      OR (owner_user_id IS NOT NULL AND assigned_at IS NOT NULL)))
    OR (status='completed' AND owner_user_id IS NOT NULL AND assigned_at IS NOT NULL AND completed_at IS NOT NULL)
  )
);
INSERT INTO incidents_new(id,incident_number,headline,details,status,created_by,owner_user_id,
  created_at,updated_at,assigned_at,completed_at,version)
SELECT id,printf('INC-%06d',id),headline,details,
  CASE status WHEN 'in_progress' THEN 'assigned' ELSE status END,
  created_by,owner_user_id,created_at,updated_at,assigned_at,completed_at,version FROM incidents;
CREATE TABLE migration_0004_incident_departments AS SELECT * FROM incident_departments;
CREATE TABLE migration_0004_incident_team AS SELECT * FROM incident_team;
CREATE TABLE migration_0004_incident_rcas AS SELECT * FROM incident_rcas;
CREATE TABLE migration_0004_rca_supporters AS SELECT * FROM rca_supporters;
CREATE TABLE migration_0004_incident_events AS SELECT * FROM incident_events;
CREATE TABLE migration_0004_incident_updates_log AS SELECT * FROM incident_updates_log;
DELETE FROM rca_supporters;
DELETE FROM incident_rcas;
DELETE FROM incident_departments;
DELETE FROM incident_team;
DELETE FROM incident_events;
DELETE FROM incident_updates_log;
DROP TABLE incidents;
ALTER TABLE incidents_new RENAME TO incidents;
INSERT INTO incident_departments SELECT * FROM migration_0004_incident_departments;
DROP TABLE migration_0004_incident_departments;
INSERT INTO incident_team SELECT * FROM migration_0004_incident_team;
DROP TABLE migration_0004_incident_team;
INSERT INTO incident_rcas SELECT * FROM migration_0004_incident_rcas;
DROP TABLE migration_0004_incident_rcas;
INSERT INTO rca_supporters SELECT * FROM migration_0004_rca_supporters;
DROP TABLE migration_0004_rca_supporters;
INSERT INTO incident_events SELECT * FROM migration_0004_incident_events;
DROP TABLE migration_0004_incident_events;
INSERT INTO incident_updates_log SELECT * FROM migration_0004_incident_updates_log;
DROP TABLE migration_0004_incident_updates_log;
CREATE INDEX idx_incidents_created_at ON incidents(created_at,id);
CREATE INDEX idx_incidents_status_created ON incidents(status,created_at,id);
CREATE INDEX idx_incidents_owner_status ON incidents(owner_user_id,status,id);
CREATE INDEX idx_incidents_completed_at ON incidents(completed_at,id);
CREATE INDEX idx_incidents_priority ON incidents(priority,created_at,id);
