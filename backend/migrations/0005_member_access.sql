CREATE TABLE knowledge_document_requests (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id TEXT NOT NULL REFERENCES users(id),
  document_id INTEGER NOT NULL REFERENCES knowledge_documents(id),
  request_text TEXT NOT NULL CHECK (length(trim(request_text)) > 0),
  requested_at TEXT NOT NULL,
  UNIQUE(user_id,document_id)
);
CREATE TABLE knowledge_document_incidents (
  document_id INTEGER PRIMARY KEY REFERENCES knowledge_documents(id),
  incident_id INTEGER NOT NULL UNIQUE REFERENCES incidents(id)
);
CREATE INDEX idx_knowledge_requests_user ON knowledge_document_requests(user_id,document_id);

-- Publish existing RCAs without exposing the rest of the knowledge catalog.
CREATE TABLE migration_0005_rca_map (incident_id INTEGER PRIMARY KEY,document_id INTEGER UNIQUE);
INSERT INTO migration_0005_rca_map
SELECT incident_id,(SELECT coalesce(max(id),0) FROM knowledge_documents)
  + row_number() OVER (ORDER BY incident_id) FROM incident_rcas;
INSERT INTO knowledge_documents(id,kind,module,title,body,created_by,updated_by,created_at,updated_at)
SELECT m.document_id,'technical_doc','incident_rca',i.incident_number || ' RCA: ' || i.headline,
  r.narrative,r.submitted_by,r.submitted_by,r.submitted_at,r.submitted_at
FROM migration_0005_rca_map m JOIN incident_rcas r ON r.incident_id=m.incident_id
JOIN incidents i ON i.id=m.incident_id;
INSERT INTO knowledge_document_incidents(document_id,incident_id)
SELECT document_id,incident_id FROM migration_0005_rca_map;
INSERT INTO knowledge_document_departments(document_id,department_code)
SELECT m.document_id,x.department_code FROM migration_0005_rca_map m
JOIN incident_departments x ON x.incident_id=m.incident_id;
DROP TABLE migration_0005_rca_map;
