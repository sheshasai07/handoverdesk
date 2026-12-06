"""Typed, actor-bound CrewAI tools. No tool accepts a connection or actor ID."""

from dataclasses import dataclass, field
from typing import Any

from app.services import incidents, knowledge, tracker

from .models import (IncidentSearchResult, IncidentToolResult, KnowledgeSearchResult,
                     KnowledgeToolResult, PersonActivityResult, SummaryResult, TimeseriesResult)


WORKER_SCOPES = {
    "Incident Creation": ("create_incident",),
    "Incident Retrieval": ("get_incident", "search_incidents"),
    "Incident Assignment": ("get_incident", "claim_incident"),
    "RCA": ("get_incident", "close_incident"),
    "Update Incident": ("get_incident", "update_incident"),
    "Tracker": ("incident_summary", "incident_timeseries", "person_activity"),
    "Knowledge": ("search_knowledge", "get_knowledge_document", "save_knowledge_document"),
}

MUTATIONS = {"create_incident", "claim_incident", "close_incident", "update_incident", "save_knowledge_document"}


@dataclass
class ToolContext:
    connection: Any
    actor_id: str
    allow_mutations: bool = False
    actions: list[dict] = field(default_factory=list)
    references: list[dict] = field(default_factory=list)
    needs_input: list[str] = field(default_factory=list)

    def require_write(self):
        if not self.allow_mutations:
            raise PermissionError("This runner call was not authorized to mutate data")

    def record(self, name: str, result: dict):
        if name in MUTATIONS:
            action = {"tool": name}
            for key in ("incident_number", "status", "version"):
                if key in result:
                    action[key] = result[key]
            if name == "save_knowledge_document":
                action["document_id"] = result["id"]
            self.actions.append(action)
        candidates = result.get("items", []) if "items" in result else [result]
        for item in candidates:
            reference = None
            if "incident_number" in item:
                reference = {"incident_number": item["incident_number"]}
            elif name in ("search_knowledge", "get_knowledge_document", "save_knowledge_document") and "id" in item:
                reference = {"document_id": item["id"]}
            if reference is not None and reference not in self.references:
                self.references.append(reference)
        return result


def make_tools(context: ToolContext):
    """Build one registry of tools, then assign only allowlisted entries to agents."""
    from crewai.tools import tool

    @tool("route_request")
    def route_request(request: str) -> dict:
        """List the specialist roles available to handle a user request."""
        return {"request": request, "specialists": list(WORKER_SCOPES)}

    @tool("request_missing_fields")
    def request_missing_fields(fields: list[str]) -> dict:
        """Record required fields that the user must provide before a tool call."""
        context.needs_input.extend(value for value in fields if value and value not in context.needs_input)
        return {"needs_input": list(context.needs_input)}

    @tool("compose_response")
    def compose_response(answer: str, needs_input: list[str] | None = None) -> dict:
        """Prepare an answer and missing-field list without claiming any data writes."""
        if needs_input:
            context.needs_input.extend(value for value in needs_input if value and value not in context.needs_input)
        return {"answer": answer, "needs_input": list(context.needs_input)}

    @tool("create_incident", result_schema=IncidentToolResult)
    def create_incident(headline: str, details: str, department_codes: list[str]) -> dict:
        """Create an open incident with one or more active departments."""
        context.require_write()
        return context.record("create_incident", incidents.create_incident(context.connection, context.actor_id, headline, details, department_codes))

    @tool("get_incident", result_schema=IncidentToolResult)
    def get_incident(incident_number: str) -> dict:
        """Retrieve an incident by its exact public number."""
        return context.record("get_incident", incidents.get_incident(context.connection, context.actor_id, incident_number))

    @tool("search_incidents", result_schema=IncidentSearchResult)
    def search_incidents(created_from: str | None = None, created_to: str | None = None, status: str | None = None, department_code: str | None = None, owner_user_id: str | None = None, limit: int = 25, cursor: str | None = None) -> dict:
        """Search incidents by UTC creation dates, status, department, or owner."""
        result = incidents.search_incidents(context.connection, context.actor_id, created_from=created_from, created_to=created_to, status=status, department_code=department_code, owner_user_id=owner_user_id, limit=limit, cursor=cursor)
        return context.record("search_incidents", result)

    @tool("claim_incident", result_schema=IncidentToolResult)
    def claim_incident(incident_number: str, owner_user_id: str, team_user_ids: list[str], version: int) -> dict:
        """Claim an open incident for the authenticated actor with an active team."""
        context.require_write()
        result = incidents.claim_incident(context.connection, incident_number, context.actor_id, owner_user_id, team_user_ids, version)
        return context.record("claim_incident", result)

    @tool("close_incident", result_schema=IncidentToolResult)
    def close_incident(incident_number: str, version: int, narrative: str, supporters: list[dict[str, Any]]) -> dict:
        """Close an assigned incident with RCA narrative and internal or external supporters."""
        context.require_write()
        result = incidents.close_incident(context.connection, incident_number, context.actor_id, version, narrative, supporters)
        return context.record("close_incident", result)

    @tool("update_incident", result_schema=IncidentToolResult)
    def update_incident(incident_number: str, version: int, reason: str, headline: str | None = None, details: str | None = None, department_codes: list[str] | None = None, owner_user_id: str | None = None, team_user_ids: list[str] | None = None) -> dict:
        """Update editable incident fields or transfer ownership with a nonblank reason."""
        context.require_write()
        result = incidents.update_incident(context.connection, incident_number, context.actor_id, version, reason=reason, headline=headline, details=details, department_codes=department_codes, owner_user_id=owner_user_id, team_user_ids=team_user_ids)
        return context.record("update_incident", result)

    @tool("incident_summary", result_schema=SummaryResult)
    def incident_summary(start: str, end: str, department_code: str | None = None) -> dict:
        """Return created, completed, and status counts for a UTC range; admin only."""
        return tracker.incident_summary(context.connection, context.actor_id, start, end, department_code)

    @tool("incident_timeseries", result_schema=TimeseriesResult)
    def incident_timeseries(start: str, end: str, bucket: str = "day", department_code: str | None = None) -> dict:
        """Return created and completed counts by UTC day or month; admin only."""
        return {"items": tracker.incident_timeseries(context.connection, context.actor_id, start, end, bucket, department_code)}

    @tool("person_activity", result_schema=PersonActivityResult)
    def person_activity(user_id: str, start: str | None = None, end: str | None = None) -> dict:
        """Return assigned, helped, and resolved counts for oneself or as admin."""
        return tracker.person_activity(context.connection, context.actor_id, user_id, start, end)

    @tool("search_knowledge", result_schema=KnowledgeSearchResult)
    def search_knowledge(query: str | None = None, kind: str | None = None, module: str | None = None, department_code: str | None = None, limit: int = 25, cursor: str | None = None) -> dict:
        """Search unarchived knowledge documents using FTS5 or catalog filters."""
        result = knowledge.search_knowledge(context.connection, context.actor_id, query=query, kind=kind, module=module, department_code=department_code, limit=limit, cursor=cursor)
        return context.record("search_knowledge", result)

    @tool("get_knowledge_document", result_schema=KnowledgeToolResult)
    def get_knowledge_document(document_id: int) -> dict:
        """Retrieve an unarchived knowledge document by ID."""
        result = knowledge.get_knowledge_document(context.connection, context.actor_id, document_id)
        return context.record("get_knowledge_document", result)

    @tool("save_knowledge_document", result_schema=KnowledgeToolResult)
    def save_knowledge_document(kind: str, module: str, title: str, body: str, department_codes: list[str], source_url: str | None = None, version_label: str | None = None) -> dict:
        """Save a knowledge document for an admin actor."""
        context.require_write()
        result = knowledge.save_knowledge_document(context.connection, context.actor_id, kind=kind, module=module, title=title, body=body, department_codes=department_codes, source_url=source_url, version_label=version_label)
        return context.record("save_knowledge_document", result)

    return {entry.name: entry for entry in (
        route_request, request_missing_fields, compose_response,
        create_incident, get_incident, search_incidents, claim_incident,
        close_incident, update_incident, incident_summary,
        incident_timeseries, person_activity, search_knowledge,
        get_knowledge_document, save_knowledge_document,
    )}
