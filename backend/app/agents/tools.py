"""One table-scoped CRUD tool per agent; all writes retain service authorization."""
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4
import json
from threading import RLock
from pydantic import ValidationError

from app.services import incidents, knowledge, tracker
from app.services.common import actor, rows
from app.api.models import IncidentCreate, IncidentClaim, IncidentUpdate, IncidentClose, KnowledgeCreate, KnowledgeUpdate
from .events import StreamCancelled, public_data

WORKER_SCOPES = {
    "Supervisor": {"incidents": ("read",), "users": ("read",), "departments": ("read",), "knowledge_documents": ("read",)},
    "Incident Creation": {"incidents": ("create", "read"), "departments": ("read",)},
    "Incident Retrieval": {"incidents": ("read",), "users": ("read",), "departments": ("read",)},
    "Incident Assignment": {"incidents": ("read", "update"), "users": ("read",)},
    "RCA": {"incidents": ("read", "update"), "knowledge_documents": ("read",)},
    "Update Incident": {"incidents": ("read", "update"), "users": ("read",), "departments": ("read",)},
    "Tracker": {"incidents": ("read",), "users": ("read",)},
    "Knowledge": {"knowledge_documents": ("create", "read", "update", "delete"), "departments": ("read",)},
}
MUTATIONS = {"create_incident", "claim_incident", "close_incident", "update_incident", "save_knowledge_document", "update_knowledge_document", "archive_knowledge_document", "request_knowledge_document"}

@dataclass
class ToolContext:
    connection: Any
    actor_id: str
    allow_mutations: bool = False
    actions: list[dict] = field(default_factory=list)
    references: list[dict] = field(default_factory=list)
    allow_incident_create: bool = False
    on_event: Any = None
    cancelled: Any = None
    created: dict = field(default_factory=dict)
    lock: Any = field(default_factory=RLock, repr=False)

    def check_cancelled(self):
        if self.cancelled and self.cancelled():
            raise StreamCancelled()

    def require_write(self):
        self.check_cancelled()
        if not self.allow_mutations:
            raise PermissionError("This operation did not authorize database changes")

    def record(self, name, result):
        if name in MUTATIONS:
            action = {"tool": "table_crud", "operation": name}
            for key in ("incident_number", "status", "version"):
                if key in result:
                    action[key] = result[key]
            if "knowledge_document" in name:
                action["document_id"] = result["id"]
            if action not in self.actions:
                self.actions.append(action)
        for item in result.get("items", [result]):
            reference = {"incident_number": item["incident_number"]} if "incident_number" in item else ({"document_id": item["id"]} if "knowledge" in name and "id" in item and name != "archive_knowledge_document" else None)
            if reference and reference not in self.references:
                self.references.append(reference)
        return result


def _fields(values, allowed):
    unknown = set(values) - set(allowed)
    if unknown:
        raise ValueError("Unsupported fields: " + ", ".join(sorted(unknown)))


def _dispatch(context, role, operation, table, data, filters):
    db, user_id = context.connection, context.actor_id
    if operation == "read":
        if data:
            raise ValueError("Read operations use filters, not data")
        if table == "users":
            _fields(filters, ("id", "query", "limit"))
            limit = filters.get("limit", 25)
            if not isinstance(limit, int) or not 1 <= limit <= 100:
                raise ValueError("limit must be 1 through 100")
            pattern = "%" + str(filters.get("query", "")).strip() + "%"
            extra, params = (" AND id=?", [filters["id"]]) if filters.get("id") else ("", [])
            return {"items": rows(db.execute("SELECT id,display_name,email,role FROM users WHERE is_active=1 AND (display_name LIKE ? OR email LIKE ?)" + extra + " ORDER BY display_name LIMIT ?", (pattern, pattern, *params, limit)))}
        if table == "departments":
            _fields(filters, ())
            return {"items": rows(db.execute("SELECT code,name FROM departments WHERE is_active=1 ORDER BY name"))}
        if table == "knowledge_documents":
            if "document_id" in filters:
                _fields(filters, ("document_id", "view"))
                if filters.get("view") == "file":
                    raise PermissionError("Open original uploaded files in the Knowledge section; Chat has no extracted copy")
                if filters.get("view") is not None:
                    raise ValueError("Unknown document view")
                return context.record("get_knowledge_document", knowledge.get_knowledge_document(db, user_id, filters["document_id"]))
            _fields(filters, ("query", "kind", "module", "department_code", "limit", "cursor"))
            return context.record("search_knowledge", knowledge.search_knowledge(db, user_id, **filters))
        if filters.get("report"):
            if role != "Tracker":
                raise PermissionError("This agent cannot run reports")
            _fields(filters, ("report", "start", "end", "user_id", "bucket", "department_code"))
            report = filters["report"]
            if report == "person_activity":
                return tracker.person_activity(db, user_id, filters.get("user_id", user_id), filters.get("start"), filters.get("end"))
            if "start" not in filters or "end" not in filters:
                raise ValueError("Report start and end dates are required")
            if report == "summary":
                return tracker.incident_summary(db, user_id, filters["start"], filters["end"], filters.get("department_code"))
            if report == "timeseries":
                return {"items": tracker.incident_timeseries(db, user_id, filters["start"], filters["end"], filters.get("bucket", "day"), filters.get("department_code"))}
            raise ValueError("Unknown report")
        if "incident_number" in filters:
            _fields(filters, ("incident_number", "view", "summary"))
            if filters.get("view") == "events":
                if role == "Incident Creation":
                    creator = db.execute("SELECT created_by FROM incidents WHERE incident_number=?", (filters["incident_number"],)).fetchone()
                    if creator is None or creator[0] != user_id:
                        raise incidents.NotFound("Incident not found")
                return {"items": incidents.get_incident_events(db, user_id, filters["incident_number"], summary=filters.get("summary", False))}
            if filters.get("view") is not None:
                raise ValueError("Unknown incident view")
            incident = incidents.get_incident(db, user_id, filters["incident_number"])
            if role == "Incident Creation" and incident["created_by"] != user_id:
                raise incidents.NotFound("Incident not found")
            return context.record("get_incident", incident)
        _fields(filters, ("query", "created_from", "created_to", "status", "department_code", "owner_user_id", "limit", "cursor", "relationship", "personal", "summary"))
        if role == "Incident Creation":
            filters = {**filters, "personal": True, "relationship": "created"}
        filters.setdefault("summary", True)
        return context.record("search_incidents", incidents.search_incidents(db, user_id, **filters))
    if filters:
        raise ValueError("Write operations put their record identifier in data")
    if table == "incidents":
        if operation == "create":
            if not context.allow_incident_create:
                raise PermissionError("Incident creation was not authorized for this chat request")
            _fields(data, ("headline", "details", "department_codes", "priority", "custom_departments", "request_id"))
            values = IncidentCreate.model_validate(data).model_dump()
            key = json.dumps(values, sort_keys=True)
            if key in context.created:
                return context.created[key]
            values["request_id"] = values.get("request_id") or str(uuid4())
            result = context.record("create_incident", incidents.create_incident(db, user_id, **values))
            context.created[key] = result
            return result
        fields = dict(data)
        action = fields.pop("action", "update")
        number, version = fields.pop("incident_number", None), fields.pop("version", None)
        if not number or not isinstance(version, int):
            raise ValueError("An incident number and current version are required")
        if role == "Incident Assignment" and action == "claim":
            _fields(fields, ("owner_user_id", "team_user_ids"))
            if not fields.get("owner_user_id") or not fields.get("team_user_ids"):
                raise ValueError("Select the resolution assignee and response team")
            values = IncidentClaim.model_validate({"version":version,**fields})
            return context.record("claim_incident", incidents.claim_incident(db, number, user_id, values.owner_user_id, values.team_user_ids, values.version))
        if role == "RCA" and action == "close":
            _fields(fields, ("narrative", "supporters"))
            values = IncidentClose.model_validate({"version":version,**fields})
            return context.record("close_incident", incidents.close_incident(db, number, user_id, values.version, values.narrative, [item.model_dump(exclude_none=True) for item in values.supporters]))
        if role == "Update Incident" and action == "update":
            _fields(fields, ("reason", "headline", "details", "priority", "status", "department_codes", "owner_user_id", "team_user_ids"))
            if "reason" not in fields:
                raise ValueError("A reason for the update is required")
            values = IncidentUpdate.model_validate({"version":version,**fields}).model_dump(exclude_unset=True)
            values.pop("version")
            return context.record("update_incident", incidents.update_incident(db, number, user_id, version, **values))
        raise PermissionError("This incident operation is outside the agent's scope")
    if table == "knowledge_documents":
        if operation == "create":
            _fields(data, ("kind", "module", "title", "body", "department_codes", "source_url", "version_label", "kb_name", "written_by", "attachment"))
            values = KnowledgeCreate.model_validate(data).model_dump()
            return context.record("save_knowledge_document", knowledge.save_knowledge_document(db, user_id, **values))
        fields = dict(data)
        document_id = fields.pop("document_id", None)
        if not isinstance(document_id, int):
            raise ValueError("A document_id is required")
        if operation == "delete":
            _fields(fields, ())
            knowledge.update_knowledge_document(db, document_id, user_id, is_archived=True)
            return context.record("archive_knowledge_document", {"id": document_id, "archived": True})
        _fields(fields, ("kind", "module", "title", "body", "department_codes", "source_url", "version_label", "is_archived"))
        values = KnowledgeUpdate.model_validate(fields).model_dump(exclude_unset=True)
        result = knowledge.update_knowledge_document(db, document_id, user_id, **values)
        if fields.get("is_archived") is True:
            return context.record("archive_knowledge_document", {"id":document_id,"archived":True})
        return context.record("update_knowledge_document", result)
    raise PermissionError("This table operation is not allowed")


def execute_table_crud(context, agent_name, operation, table, data=None, filters=None):
    # CrewAI can execute multiple native tool calls concurrently. A chat lease
    # and its mutation receipts must be used serially, even in that case.
    with context.lock:
        return _execute_table_crud(context, agent_name, operation, table, data, filters)


def _execute_table_crud(context, agent_name, operation, table, data=None, filters=None):
    context.check_cancelled()
    actor(context.connection, context.actor_id)
    if operation not in WORKER_SCOPES.get(agent_name, {}).get(table, ()):
        raise PermissionError("This agent does not have this table operation")
    if operation != "read":
        context.require_write()
    data = {} if data is None else data
    filters = {} if filters is None else filters
    if not isinstance(data, dict) or not isinstance(filters, dict):
        raise ValueError("data and filters must be objects")
    operation_id = uuid4().hex
    def emit(stage, status, message, **extra):
        if context.on_event:
            context.on_event({"type":"trace","agent":agent_name,"tool":"table_crud","operation":operation,"table":table,"operation_id":operation_id,"stage":stage,"status":status,"message":message,**extra})
    emit("tool_started", "using_tool", f"{operation.title()} {table}", input=public_data({"data":data,"filters":filters}))
    try:
        result = _dispatch(context, agent_name, operation, table, data, filters)
    except ValidationError as exc:
        message = "Invalid tool fields: " + "; ".join(".".join(map(str, error["loc"])) + ": " + error["msg"] for error in exc.errors())
        emit("tool_failed", "error", message)
        raise ValueError(message) from None
    except (ValueError, PermissionError, incidents.NotFound, incidents.Conflict) as exc:
        emit("tool_failed", "error", str(exc))
        raise
    emit("tool_finished", "completed", "Database operation completed", output=public_data(result))
    return result
