-- Keep uploaded files and metadata; remove only the former extracted text copy.
-- The existing FTS update trigger removes those text tokens from the search index.
UPDATE knowledge_documents SET body=(
  SELECT filename FROM knowledge_attachments WHERE document_id=knowledge_documents.id
) WHERE EXISTS (
  SELECT 1 FROM knowledge_attachments WHERE document_id=knowledge_documents.id
);
