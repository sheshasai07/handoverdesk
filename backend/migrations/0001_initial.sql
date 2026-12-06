PRAGMA foreign_keys = ON;

CREATE TABLE users (
  id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
  email TEXT NOT NULL COLLATE NOCASE UNIQUE,
  role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
  is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
  created_at TEXT NOT NULL
);

CREATE TABLE departments (
  code TEXT PRIMARY KEY CHECK (length(trim(code)) > 0),
  name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
  is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

INSERT INTO departments (code, name) VALUES
  ('UI', 'UI'), ('BACKEND', 'Backend'),
  ('DEVOPS', 'DevOps'), ('TESTING', 'Testing');

CREATE TABLE incidents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  headline TEXT NOT NULL CHECK (length(trim(headline)) > 0),
  details TEXT NOT NULL CHECK (length(trim(details)) > 0),
  status TEXT NOT NULL DEFAULT 'open'
    CHECK (status IN ('open', 'in_progress', 'completed')),
  created_by TEXT NOT NULL REFERENCES users(id),
  owner_user_id TEXT REFERENCES users(id),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  assigned_at TEXT,
  completed_at TEXT,
  version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
  CHECK (
    (status = 'open' AND owner_user_id IS NULL AND assigned_at IS NULL AND completed_at IS NULL)
    OR (status = 'in_progress' AND owner_user_id IS NOT NULL AND assigned_at IS NOT NULL AND completed_at IS NULL)
    OR (status = 'completed' AND owner_user_id IS NOT NULL AND assigned_at IS NOT NULL AND completed_at IS NOT NULL)
  )
);

CREATE TABLE incident_departments (
  incident_id INTEGER NOT NULL REFERENCES incidents(id),
  department_code TEXT NOT NULL REFERENCES departments(code),
  PRIMARY KEY (incident_id, department_code)
);

CREATE TABLE incident_team (
  incident_id INTEGER NOT NULL REFERENCES incidents(id),
  user_id TEXT NOT NULL REFERENCES users(id),
  added_at TEXT NOT NULL,
  PRIMARY KEY (incident_id, user_id)
);

CREATE TABLE incident_rcas (
  incident_id INTEGER PRIMARY KEY REFERENCES incidents(id),
  narrative TEXT NOT NULL CHECK (length(trim(narrative)) > 0),
  submitted_by TEXT NOT NULL REFERENCES users(id),
  submitted_at TEXT NOT NULL
);

CREATE TABLE rca_supporters (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id INTEGER NOT NULL REFERENCES incident_rcas(incident_id),
  user_id TEXT REFERENCES users(id),
  external_name TEXT,
  organization TEXT,
  contribution TEXT,
  CHECK (
    (user_id IS NOT NULL AND external_name IS NULL)
    OR (user_id IS NULL AND external_name IS NOT NULL AND length(trim(external_name)) > 0)
  )
);

CREATE TABLE incident_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id INTEGER NOT NULL REFERENCES incidents(id),
  event_type TEXT NOT NULL CHECK
    (event_type IN ('created', 'assigned', 'updated', 'transferred', 'closed')),
  actor_user_id TEXT NOT NULL REFERENCES users(id),
  reason TEXT,
  before_json TEXT,
  after_json TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  CHECK (reason IS NULL OR length(trim(reason)) > 0),
  CHECK (event_type <> 'updated' AND event_type <> 'transferred'
         OR reason IS NOT NULL)
);

CREATE TABLE knowledge_documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK (kind IN ('technical_doc', 'architecture', 'library')),
  module TEXT NOT NULL CHECK (length(trim(module)) > 0),
  title TEXT NOT NULL CHECK (length(trim(title)) > 0),
  body TEXT NOT NULL CHECK (length(trim(body)) > 0),
  source_url TEXT,
  version_label TEXT,
  created_by TEXT NOT NULL REFERENCES users(id),
  updated_by TEXT NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1))
);

CREATE TABLE knowledge_document_departments (
  document_id INTEGER NOT NULL REFERENCES knowledge_documents(id),
  department_code TEXT NOT NULL REFERENCES departments(code),
  PRIMARY KEY (document_id, department_code)
);

CREATE INDEX idx_incidents_created_at ON incidents(created_at, id);
CREATE INDEX idx_incidents_status_created ON incidents(status, created_at, id);
CREATE INDEX idx_incidents_owner_status ON incidents(owner_user_id, status, id);
CREATE INDEX idx_incidents_completed_at ON incidents(completed_at, id);
CREATE INDEX idx_incident_departments_code ON incident_departments(department_code, incident_id);
CREATE INDEX idx_incident_team_user ON incident_team(user_id, incident_id);
CREATE INDEX idx_incident_events_incident ON incident_events(incident_id, id);
CREATE INDEX idx_rca_supporters_user ON rca_supporters(user_id, incident_id);
CREATE INDEX idx_knowledge_kind_module ON knowledge_documents(kind, module, id);
CREATE INDEX idx_knowledge_departments_code
  ON knowledge_document_departments(department_code, document_id);

CREATE VIRTUAL TABLE knowledge_documents_fts USING fts5(
  title, module, body,
  content='knowledge_documents', content_rowid='id',
  tokenize='unicode61'
);

CREATE TRIGGER knowledge_documents_ai AFTER INSERT ON knowledge_documents BEGIN
  INSERT INTO knowledge_documents_fts(rowid, title, module, body)
  VALUES (new.id, new.title, new.module, new.body);
END;
CREATE TRIGGER knowledge_documents_ad AFTER DELETE ON knowledge_documents BEGIN
  INSERT INTO knowledge_documents_fts(knowledge_documents_fts, rowid, title, module, body)
  VALUES ('delete', old.id, old.title, old.module, old.body);
END;
CREATE TRIGGER knowledge_documents_au AFTER UPDATE OF title, module, body
ON knowledge_documents BEGIN
  INSERT INTO knowledge_documents_fts(knowledge_documents_fts, rowid, title, module, body)
  VALUES ('delete', old.id, old.title, old.module, old.body);
  INSERT INTO knowledge_documents_fts(rowid, title, module, body)
  VALUES (new.id, new.title, new.module, new.body);
END;
