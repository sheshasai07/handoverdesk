ALTER TABLE knowledge_documents ADD COLUMN kb_name TEXT;
ALTER TABLE knowledge_documents ADD COLUMN written_by TEXT;
ALTER TABLE knowledge_documents ADD COLUMN submitted_by TEXT REFERENCES users(id);
ALTER TABLE knowledge_documents ADD COLUMN submitted_at TEXT;
UPDATE knowledge_documents SET kb_name=title,
  written_by=(SELECT display_name FROM users WHERE users.id=knowledge_documents.created_by),
  submitted_by=created_by,submitted_at=created_at;
CREATE TABLE knowledge_attachments (
  document_id INTEGER PRIMARY KEY REFERENCES knowledge_documents(id),
  filename TEXT NOT NULL,
  content_type TEXT NOT NULL,
  size_bytes INTEGER NOT NULL CHECK (size_bytes > 0 AND size_bytes <= 5242880),
  content BLOB NOT NULL,
  uploaded_at TEXT NOT NULL
);
