"""Shared knowledge catalog with author-controlled writes and FTS5 search."""

import base64
import json
import re

from .common import actor, departments, dumps, now, require_text, row, rows, transaction
from .incidents import NotFound


KINDS = ("technical_doc", "architecture", "library")

DOCUMENT_FIELDS = """d.id,d.kind,d.module,d.title,
    CASE WHEN a.document_id IS NULL THEN d.body ELSE '' END AS body,
    d.source_url,d.version_label,d.created_by,d.updated_by,d.created_at,d.updated_at,d.is_archived,
    coalesce(nullif(d.kb_name,''),d.title) AS kb_name,
    coalesce(nullif(d.written_by,''),author.display_name) AS written_by,
    coalesce(nullif(d.submitted_by,''),d.created_by) AS submitted_by,
    coalesce(nullif(d.submitted_at,''),d.created_at) AS submitted_at,
    submitter.display_name AS submitted_by_name,
    CASE WHEN a.document_id IS NULL THEN NULL ELSE json_object('filename',a.filename,'content_type',a.content_type,'size_bytes',a.size_bytes,'uploaded_at',a.uploaded_at) END AS _attachment_json,
    (SELECT json_group_array(department_code) FROM (SELECT department_code FROM knowledge_document_departments WHERE document_id=d.id ORDER BY department_code)) AS _departments_json"""
DOCUMENT_JOINS = """ JOIN users author ON author.id=d.created_by
    JOIN users submitter ON submitter.id=coalesce(nullif(d.submitted_by,''),d.created_by)
    LEFT JOIN knowledge_attachments a ON a.document_id=d.id"""


def _decode_documents(items):
    for doc in items:
        doc["attachment"] = json.loads(doc.pop("_attachment_json") or "null")
        doc["department_codes"] = json.loads(doc.pop("_departments_json"))
        doc.pop("rank", None)
    return items


def get_knowledge_document(connection, actor_id, document_id):
    actor(connection, actor_id)
    doc = row(connection.execute("SELECT " + DOCUMENT_FIELDS + " FROM knowledge_documents d" + DOCUMENT_JOINS + " WHERE d.id=? AND d.is_archived=0", (document_id,)))
    if doc is None:
        raise NotFound("Knowledge document not found")
    return _decode_documents([doc])[0]


def request_knowledge_document(connection, actor_id, *, document_id=None, title=None, request_text):
    """An explicit request grants this user access to exactly one named document."""
    actor(connection, actor_id)
    request_text = require_text(request_text, "document request")
    if (document_id is None) == (title is None):
        raise ValueError("Request one document by its DOC-ID or exact title")
    if document_id is not None:
        if isinstance(document_id, bool) or not isinstance(document_id, int) or document_id < 1:
            raise ValueError("Invalid document ID")
        match = connection.execute("SELECT id FROM knowledge_documents WHERE id=? AND is_archived=0", (document_id,)).fetchone()
    else:
        title = require_text(title, "document title")
        matches = connection.execute("SELECT id FROM knowledge_documents WHERE title=? COLLATE NOCASE AND is_archived=0 LIMIT 2", (title,)).fetchall()
        if len(matches) > 1:
            raise ValueError("That title is ambiguous; request the document by DOC-ID")
        match = matches[0] if matches else None
    if match is None:
        raise NotFound("Requested knowledge document not found")
    with transaction(connection):
        connection.execute("INSERT INTO knowledge_document_requests(user_id,document_id,request_text,requested_at) VALUES(?,?,?,?) ON CONFLICT(user_id,document_id) DO UPDATE SET request_text=excluded.request_text,requested_at=excluded.requested_at", (actor_id, match[0], request_text, now()))
        result = get_knowledge_document(connection, actor_id, match[0])
    return result


def publish_rca_document(connection, incident_id):
    """Called inside RCA closure's transaction; authors gain access through the link."""
    saved = row(connection.execute("SELECT i.incident_number,i.headline,r.narrative,r.submitted_by,r.submitted_at FROM incidents i JOIN incident_rcas r ON r.incident_id=i.id WHERE i.id=?", (incident_id,)))
    if saved is None:
        raise ValueError("An authored RCA is required before publishing its document")
    title = saved["incident_number"] + " RCA: " + saved["headline"]
    author = connection.execute("SELECT display_name FROM users WHERE id=?", (saved["submitted_by"],)).fetchone()[0]
    cursor = connection.execute("INSERT INTO knowledge_documents(kind,module,title,body,created_by,updated_by,created_at,updated_at,kb_name,written_by,submitted_by,submitted_at) VALUES('technical_doc','incident_rca',?,?,?,?,?,?,?,?,?,?)", (title, saved["narrative"], saved["submitted_by"], saved["submitted_by"], saved["submitted_at"], saved["submitted_at"], title, author, saved["submitted_by"], saved["submitted_at"]))
    document_id = cursor.lastrowid
    connection.execute("INSERT INTO knowledge_document_incidents VALUES(?,?)", (document_id, incident_id))
    connection.execute("INSERT INTO knowledge_document_departments SELECT ?,department_code FROM incident_departments WHERE incident_id=?", (document_id, incident_id))
    return document_id


def save_knowledge_document(connection, actor_id, *, kind, module, title, body, department_codes, source_url=None, version_label=None, kb_name=None, written_by=None, attachment=None):
    actor(connection, actor_id)
    uploaded = None
    if attachment is not None:
        actor(connection, actor_id, admin=True)
        from .documents import validate_document
        if not isinstance(attachment, dict) or set(attachment) != {"filename", "data"}:
            raise ValueError("Provide the document filename and data")
        uploaded = validate_document(**attachment)
        body = uploaded["filename"]
    if kind not in KINDS:
        raise ValueError("Invalid document kind")
    module, title, body = (require_text(value, field) for value, field in ((module, "module"), (title, "title"), (body, "body")))
    codes = departments(connection, department_codes)
    kb_name = require_text(kb_name, "knowledge base name") if kb_name is not None else title
    written_by = require_text(written_by, "written by") if written_by is not None else connection.execute("SELECT display_name FROM users WHERE id=?", (actor_id,)).fetchone()[0]
    if len(kb_name) > 300 or len(written_by) > 200:
        raise ValueError("KB name must be at most 300 characters and author at most 200")
    timestamp = now()
    with transaction(connection):
        cursor = connection.execute("INSERT INTO knowledge_documents(kind,module,title,body,source_url,version_label,created_by,updated_by,created_at,updated_at,kb_name,written_by,submitted_by,submitted_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (kind, module, title, body, source_url, version_label, actor_id, actor_id, timestamp, timestamp, kb_name, written_by, actor_id, timestamp))
        document_id = cursor.lastrowid
        for code in codes:
            connection.execute("INSERT INTO knowledge_document_departments VALUES(?,?)", (document_id, code))
        if uploaded:
            connection.execute("INSERT INTO knowledge_attachments VALUES(?,?,?,?,?,?)", (document_id, uploaded["filename"], uploaded["content_type"], len(uploaded["content"]), uploaded["content"], timestamp))
        result = get_knowledge_document(connection, actor_id, document_id)
    return result


def get_knowledge_file(connection, actor_id, document_id):
    get_knowledge_document(connection, actor_id, document_id)
    attachment = row(connection.execute("SELECT filename,content_type,content FROM knowledge_attachments WHERE document_id=?", (document_id,)))
    if attachment is None:
        raise NotFound("This knowledge document has no uploaded file")
    return attachment


def update_knowledge_document(connection, document_id, actor_id, *, kind=None, module=None, title=None, body=None, department_codes=None, source_url=None, version_label=None, is_archived=None):
    user = actor(connection, actor_id)
    with transaction(connection):
        before = get_knowledge_document(connection, actor_id, document_id)
        if user["role"] != "admin" and before["created_by"] != actor_id:
            raise PermissionError("Only the document author or admin can edit this document")
        if before["attachment"] and body is not None:
            raise ValueError("Uploaded file content cannot be edited as text")
        kind = kind if kind is not None else before["kind"]
        if kind not in KINDS:
            raise ValueError("Invalid document kind")
        module = require_text(module, "module") if module is not None else before["module"]
        title = require_text(title, "title") if title is not None else before["title"]
        body = require_text(body, "body") if body is not None else (before["attachment"]["filename"] if before["attachment"] else before["body"])
        codes = departments(connection, department_codes) if department_codes is not None else before["department_codes"]
        connection.execute("UPDATE knowledge_documents SET kind=?,module=?,title=?,body=?,source_url=?,version_label=?,updated_by=?,updated_at=?,is_archived=?,kb_name=? WHERE id=?", (kind, module, title, body, before["source_url"] if source_url is None else source_url, before["version_label"] if version_label is None else version_label, actor_id, now(), before["is_archived"] if is_archived is None else int(is_archived), title, document_id))
        if department_codes is not None:
            connection.execute("DELETE FROM knowledge_document_departments WHERE document_id=?", (document_id,))
            for code in codes:
                connection.execute("INSERT INTO knowledge_document_departments VALUES(?,?)", (document_id, code))
        result = None if is_archived else get_knowledge_document(connection, actor_id, document_id)
    return result


def search_knowledge(connection, actor_id, *, query=None, kind=None, module=None, department_code=None, limit=25, cursor=None):
    actor(connection, actor_id)
    return _search_documents(connection, actor_id, query=query, kind=kind, module=module, department_code=department_code, limit=limit, cursor=cursor)


def _search_documents(connection, actor_id, *, query=None, kind=None, module=None, department_code=None, limit=25, cursor=None):
    if kind is not None and kind not in KINDS:
        raise ValueError("Invalid document kind")
    if department_code is not None:
        departments(connection, [department_code])
    if not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    clauses, params = ["d.is_archived=0"], []
    join = ""
    if query is not None:
        query = require_text(query, "query")
        join = " JOIN knowledge_documents_fts ON knowledge_documents_fts.rowid=d.id"
        clauses.append("knowledge_documents_fts MATCH ?")
        terms = re.findall(r"\w+", query, flags=re.UNICODE)
        if not terms:
            return {"items": [], "next_cursor": None}
        params.append(" AND ".join('"' + term + '"*' for term in terms))
    for field, value in (("kind", kind), ("module", module)):
        if value is not None:
            clauses.append(f"d.{field}=?")
            params.append(value)
    if department_code:
        clauses.append("EXISTS(SELECT 1 FROM knowledge_document_departments x WHERE x.document_id=d.id AND x.department_code=?)")
        params.append(department_code)
    rank_cursor = None
    if cursor:
        try:
            decoded = json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
            if query is not None:
                rank_cursor, last_id = decoded
                rank_cursor, last_id = float(rank_cursor), int(last_id)
            else:
                last_id = int(decoded)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError("Invalid cursor") from exc
        if query is not None:
            clauses.append("(bm25(knowledge_documents_fts),d.id)>(?,?)")
            params.extend((rank_cursor, last_id))
        else:
            clauses.append("d.id<?")
            params.append(last_id)
    projection = DOCUMENT_FIELDS + (",bm25(knowledge_documents_fts) AS rank" if query is not None else "")
    order = "rank,d.id" if query is not None else "d.id DESC"
    sql = "SELECT " + projection + " FROM knowledge_documents d" + DOCUMENT_JOINS + join + " WHERE " + " AND ".join(clauses) + " ORDER BY " + order + " LIMIT ?"
    matches = rows(connection.execute(sql, tuple(params + [limit + 1])))
    next_cursor = None
    if len(matches) > limit:
        last = matches[limit - 1]
        position = [last["rank"], last["id"]] if query is not None else last["id"]
        next_cursor = base64.urlsafe_b64encode(dumps(position).encode()).decode()
    return {"items": _decode_documents(matches[:limit]), "next_cursor": next_cursor}
