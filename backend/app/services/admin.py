"""Read-only admin inspection of application tables; credential columns stay private."""
from .common import actor, rows

TABLES = (
    "incidents", "users", "departments", "incident_departments", "incident_team",
    "incident_rcas", "rca_supporters", "incident_events", "incident_updates_log",
    "knowledge_documents", "knowledge_document_departments", "knowledge_document_requests",
    "knowledge_document_incidents", "knowledge_attachments", "schema_migrations",
)


def schema_columns(connection):
    """Read the allowlisted schema once at startup, without fetching table data."""
    result = {name: [] for name in TABLES}
    placeholders = ",".join("?" for _ in TABLES)
    records = connection.execute("SELECT s.name,p.name FROM sqlite_schema s JOIN pragma_table_info(s.name) p WHERE s.type='table' AND s.name IN (" + placeholders + ") ORDER BY s.name,p.cid", TABLES).fetchall()
    for name, column in records:
        if column not in {"password_hash", "content"}:
            result[name].append(column)
    return result


def list_tables(connection, actor_id):
    actor(connection, actor_id, admin=True)
    return [{"name": name, "label": name.replace("_", " ").title()} for name in TABLES]


def read_table(connection, actor_id, name, *, limit=25, offset=0, columns=None):
    actor(connection, actor_id, admin=True)
    if name not in TABLES:
        raise ValueError("Unknown application table")
    if not isinstance(limit, int) or not 1 <= limit <= 100 or not isinstance(offset, int) or offset < 0:
        raise ValueError("Invalid table pagination")
    if columns is None:
        columns = [record[1] for record in connection.execute(f'PRAGMA table_info("{name}")').fetchall() if record[1] not in {"password_hash", "content"}]
    columns = [column for column in columns if column not in {"password_hash", "content"}]
    selected = ",".join('"' + column.replace('"', '""') + '"' for column in columns)
    order = '"id"' if "id" in columns else '"' + columns[0] + '"'
    items = rows(connection.execute(f'SELECT {selected},(SELECT count(*) FROM "{name}") AS __admin_total FROM "{name}" ORDER BY {order} DESC LIMIT ? OFFSET ?', (limit, offset)))
    total = items[0]["__admin_total"] if items else connection.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
    for item in items:
        item.pop("__admin_total")
    return {"table": name, "columns": columns, "items": items, "total": total, "limit": limit, "offset": offset}
