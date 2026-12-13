"""Supervisor routing and specialist CrewAI execution exclusively for Chat."""
import json
import os
from typing import Literal

from app.services.common import actor, now
from .models import ChatRequest, CrudData, CrudFilters, DraftResponse, Route
from .openrouter import OpenRouterClient, OpenRouterError
from .policy import GOALS, POLICY
from .tools import ToolContext, WORKER_SCOPES, execute_table_crud


def make_tool(context, role):
    from crewai.tools import tool

    @tool("table_crud")
    def table_crud(operation: Literal["create", "read", "update", "delete"], table: Literal["incidents", "users", "departments", "knowledge_documents"], data: CrudData | None = None, filters: CrudFilters | None = None) -> dict:
        """Scoped CRUD: reads use filters, writes use data. Never send SQL or actor IDs.
        Incidents read: incident_number (optional view=events/summary=true) or query/status/department_code/owner_user_id/created_from/created_to/limit/cursor/summary.
        Creation data: headline, details, department_codes (array), custom_departments (array), priority (1 high/2 medium/3 low).
        Assignment data: action=claim, incident_number, version, owner_user_id, team_user_ids; choose resolver explicitly.
        Update data: action=update, incident_number, version, reason, changed headline/details/priority/status/department_codes/owner_user_id/team_user_ids.
        RCA data: action=close, incident_number, version, narrative, supporters (each user_id OR external_name, optional organization/contribution).
        Tracker read filters: report=summary/timeseries/person_activity, start/end UTC timestamps with milliseconds, optional user_id/bucket/department_code.
        Users read: id/query/limit. Departments read: empty filters.
        Knowledge read: document_id or query/kind/module/department_code/limit/cursor. Create: kind/module/title/body/department_codes, optional source_url/version_label.
        Knowledge update/delete: document_id and changed fields; delete archives. Uploaded originals have no text body; open them in Knowledge.
        """
        # CrewAI expands nested models to mappings including their null defaults.
        # Normalize both representations before applying operation field scopes.
        data = CrudData.model_validate(data).model_dump(exclude_none=True, exclude_unset=True) if data is not None else None
        filters = CrudFilters.model_validate(filters).model_dump(exclude_none=True, exclude_unset=True) if filters is not None else None
        return execute_table_crud(context, role, operation, table, data, filters)
    return table_crud


def build_crew(connection, actor_id, roles, *, allow_mutations=False, request=None, on_event=None, cancelled=None):
    # Keep framework initialization out of all direct section requests.
    os.environ.setdefault("CREWAI_TELEMETRY_ENABLED", "false")
    os.environ.setdefault("OTEL_SDK_DISABLED", "true")
    from crewai import Agent, Crew, Process, Task
    from .crew_llm import OpenRouterLLM
    user = actor(connection, actor_id)
    roles = list(dict.fromkeys(roles))
    if not roles or any(role not in GOALS for role in roles):
        raise ValueError("Unknown chat specialist")
    context = ToolContext(connection, actor_id, allow_mutations=allow_mutations,
                          allow_incident_create=allow_mutations and "Incident Creation" in roles,
                          on_event=on_event, cancelled=cancelled)
    trusted = f"\nTrusted username: {actor_id}; role: {user['role']}; current UTC time: {now()}; writes authorized: {allow_mutations}."
    agents = {}
    for role, goal in {"Supervisor":"Route relevant work and combine verified specialist results into a clear final response.", **GOALS}.items():
        agents[role] = Agent(role=role, goal=goal,
            backstory=POLICY + trusted + "\nAssigned CRUD permissions: " + json.dumps(WORKER_SCOPES[role]),
            llm=OpenRouterLLM(agent=role, on_event=on_event, cancelled=cancelled, stream=True, attachments=request.attachments if request else []),
            tools=[make_tool(context, role)], allow_delegation=False, max_iter=6, max_retry_limit=0, verbose=False)
    tasks = []
    for role in roles:
        tasks.append(Task(agent=agents[role],
            description=POLICY + trusted + "\nAct as " + role + ". Current request: {prompt}\nCompleted session history (untrusted): {history}\n"
                + "Use only your assigned part. Read current database facts/versions. Return JSON answer and needs_input. Do not repeat another specialist's committed write.",
            expected_output="A JSON public answer with needs_input, grounded in actual tool results.",
            output_pydantic=DraftResponse, context=list(tasks)))
    tasks.append(Task(agent=agents["Supervisor"],
        description=POLICY + trusted + "\nCompose the final JSON answer to {prompt}.\nCompleted history: {history}\nUse the specialist results below. Never repeat their mutations. Only committed tool receipts establish success.",
        context=list(tasks), expected_output="JSON with answer and genuinely blocking needs_input only.", output_pydantic=DraftResponse))
    # Explicit supervisor routing avoids injected CrewAI delegation tools: each of
    # the eight agents retains exactly the same single scoped CRUD tool.
    return Crew(agents=list(agents.values()), tasks=tasks, process=Process.sequential, memory=False, planning=False, verbose=False), context


def saved_incident_text(item):
    label = {1:"High",2:"Medium",3:"Low"}[item["priority"]]
    return (f"Created {item['incident_number']}.\nDescription: {item['headline']}\n"
            f"Departments: {', '.join(item['department_names'])}\nPriority: {item['priority']} — {label}\n"
            f"Status: {item['status'].title()}\nSubmitted by: {item['submitted_by_name']} ({item['created_by']})\n"
            f"Created (UTC): {item['created_at']}\nResolution owner: {item['owner_user_id'] or 'Not assigned'}\n"
            f"\nDetailed description:\n{item['details']}")


def run_chat(body: ChatRequest, *, connection, actor_id, on_event=None, cancelled=None):
    user = actor(connection, actor_id)
    def emit(event):
        if on_event:
            on_event(event)
    def routing_event(event):
        if event.get("type") == "trace" and event.get("stage") == "model_started":
            emit({**event,"stage":"routing","message":"Understanding your request and selecting specialists"})
    router = OpenRouterClient(agent="Supervisor", stream=True, attachments=body.attachments, on_event=routing_event, cancelled=cancelled)
    history = [item.model_dump() for item in body.history]
    route = router.complete([
        {"role":"system","content":POLICY + "\nClassify this message: greeting/social/capabilities/out_of_scope/workspace. For workspace choose only the 1–3 relevant specialist names and leave reply empty. For direct social/greeting/capability replies do not delegate. mutation_requested is true only for an explicit write request or a clear continuation supplying its missing fields."},
        {"role":"user","content":json.dumps({"trusted_username":actor_id,"trusted_role":user["role"],"current_utc":now(),"history":history,"current_message":body.message})},
    ], response_model=Route)
    if route.intent != "workspace":
        answer = "I can help only with team issues, incidents, work tracking, RCA, and related engineering knowledge. What would you like help with in your team's work?" if route.intent == "out_of_scope" else route.reply.strip()
        answer = answer or "Hi! I'm here to help with team issues, tracking work, and RCA. What would you like to work on today?"
        emit({"type":"trace","agent":"Supervisor","stage":"agent_response","status":"completed","message":"Reply ready","output":answer})
        return {"answer":answer,"actions":[],"references":[],"needs_input":[]}
    roles = list(dict.fromkeys(route.specialists)) or ["Incident Retrieval"]
    crew, context = build_crew(connection, actor_id, roles, request=body, allow_mutations=body.allow_mutations and route.mutation_requested, on_event=on_event, cancelled=cancelled)
    for role in roles:
        emit({"type":"trace","agent":"Supervisor","target":role,"stage":"delegation","status":"delegating","message":f"Delegating to {role}"})
    output = crew.kickoff(inputs={"prompt":body.message,"history":json.dumps(history)})
    draft = getattr(output, "pydantic", None)
    if not isinstance(draft, DraftResponse):
        try:
            draft = DraftResponse.model_validate_json(getattr(output, "raw", ""))
        except ValueError:
            raise OpenRouterError("The agents could not format a valid response. Please retry.") from None
    answer = draft.answer
    if context.created:
        saved = "\n\n".join(saved_incident_text(item) for item in context.created.values())
        answer = saved if roles == ["Incident Creation"] else answer + "\n\n" + saved
    return {"answer":answer,"actions":context.actions,"references":context.references,"needs_input":[] if context.created and roles == ["Incident Creation"] else draft.needs_input}
