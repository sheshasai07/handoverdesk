"""Admin-controlled knowledge catalog and FTS5 search."""

import base64
import json

from .common import actor, departments, dumps, now, require_text, row, rows, transaction
from .incidents import NotFound


KINDS = ("technical_doc", "architecture", "library")


def get_knowledge_document(connection, actor_id, document_id):
    actor(connection, actor_id)
    doc = row(connection.execute("SELECT * FROM knowledge_documents WHERE id=? AND is_archived=0", (document_id,)))
    if doc is None:
        raise NotFound("Knowledge document not found")
    doc["department_codes"] = [value[0] for value in connection.execute("SELECT department_code FROM knowledge_document_departments WHERE document_id=? ORDER BY department_code", (document_id,))]
    return doc


def save_knowledge_document(connection, actor_id, *, kind, module, title, body, department_codes, source_url=None, version_label=None):
    actor(connection, actor_id, admin=True)
    if kind not in KINDS:
        raise ValueError("Invalid document kind")
    module, title, body = (require_text(value, field) for value, field in ((module, "module"), (title, "title"), (body, "body")))
    codes = departments(connection, department_codes)
    timestamp = now()
    with transaction(connection):
        cursor = connection.execute("INSERT INTO knowledge_documents(kind,module,title,body,source_url,version_label,created_by,updated_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)", (kind, module, title, body, source_url, version_label, actor_id, actor_id, timestamp, timestamp))
        document_id = cursor.lastrowid
        for code in codes:
            connection.execute("INSERT INTO knowledge_document_departments VALUES(?,?)", (document_id, code))
        result = get_knowledge_document(connection, actor_id, document_id)
    return result


def update_knowledge_document(connection, document_id, actor_id, *, kind=None, module=None, title=None, body=None, department_codes=None, source_url=None, version_label=None, is_archived=None):
    actor(connection, actor_id, admin=True)
    with transaction(connection):
        before = get_knowledge_document(connection, actor_id, document_id)
        kind = kind if kind is not None else before["kind"]
        if kind not in KINDS:
            raise ValueError("Invalid document kind")
        module = require_text(module, "module") if module is not None else before["module"]
        title = require_text(title, "title") if title is not None else before["title"]
        body = require_text(body, "body") if body is not None else before["body"]
        codes = departments(connection, department_codes) if department_codes is not None else before["department_codes"]
        connection.execute("UPDATE knowledge_documents SET kind=?,module=?,title=?,body=?,source_url=?,version_label=?,updated_by=?,updated_at=?,is_archived=? WHERE id=?", (kind, module, title, body, before["source_url"] if source_url is None else source_url, before["version_label"] if version_label is None else version_label, actor_id, now(), before["is_archived"] if is_archived is None else int(is_archived), document_id))
        if department_codes is not None:
            connection.execute("DELETE FROM knowledge_document_departments WHERE document_id=?", (document_id,))
            for code in codes:
                connection.execute("INSERT INTO knowledge_document_departments VALUES(?,?)", (document_id, code))
        result = None if is_archived else get_knowledge_document(connection, actor_id, document_id)
    return result


def search_knowledge(connection, actor_id, *, query=None, kind=None, module=None, department_code=None, limit=25, cursor=None):
    actor(connection, actor_id)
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
        params.append(query)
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
            clauses.append("d.id>?")
            params.append(last_id)
    projection = "d.id,bm25(knowledge_documents_fts) AS rank" if query is not None else "d.id"
    order = "rank,d.id" if query is not None else "d.id"
    sql = "SELECT " + projection + " FROM knowledge_documents d" + join + " WHERE " + " AND ".join(clauses) + " ORDER BY " + order + " LIMIT ?"
    matches = rows(connection.execute(sql, tuple(params + [limit + 1])))
    items = [get_knowledge_document(connection, actor_id, match["id"]) for match in matches[:limit]]
    next_cursor = None
    if len(matches) > limit:
        last = matches[limit - 1]
        position = [last["rank"], last["id"]] if query is not None else last["id"]
        next_cursor = base64.urlsafe_b64encode(dumps(position).encode()).decode()
    return {"items": items, "next_cursor": next_cursor}
