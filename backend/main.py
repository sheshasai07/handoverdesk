"""HandOverDesk HTTP API. Run from backend/ with: uvicorn main:app --reload."""

import os
from contextlib import asynccontextmanager
from typing import Literal

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.agents import run_prompt
from app.db.connection import connect, initialize_schema
from app.services import incidents, knowledge, tracker
from app.services.common import actor, row, rows


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class IncidentCreate(StrictBody):
    headline: str
    details: str
    department_codes: list[str]


class IncidentClaim(StrictBody):
    owner_user_id: str
    team_user_ids: list[str]
    version: int


class IncidentUpdate(StrictBody):
    version: int
    reason: str
    headline: str | None = None
    details: str | None = None
    department_codes: list[str] | None = None
    owner_user_id: str | None = None
    team_user_ids: list[str] | None = None


class Supporter(StrictBody):
    user_id: str | None = None
    external_name: str | None = None
    organization: str | None = None
    contribution: str | None = None

    @model_validator(mode="after")
    def check_identity(self):
        internal = self.user_id is not None and bool(self.user_id.strip())
        external = self.external_name is not None and bool(self.external_name.strip())
        if internal == external or (self.user_id is not None and not internal) or (self.external_name is not None and not external):
            raise ValueError("Provide exactly one nonblank user_id or external_name")
        return self


class IncidentClose(StrictBody):
    version: int
    narrative: str
    supporters: list[Supporter]


class KnowledgeCreate(StrictBody):
    kind: Literal["technical_doc", "architecture", "library"]
    module: str
    title: str
    body: str
    department_codes: list[str]
    source_url: str | None = None
    version_label: str | None = None


class KnowledgeUpdate(StrictBody):
    kind: Literal["technical_doc", "architecture", "library"] | None = None
    module: str | None = None
    title: str | None = None
    body: str | None = None
    department_codes: list[str] | None = None
    source_url: str | None = None
    version_label: str | None = None
    is_archived: bool | None = None


class ChatRequest(StrictBody):
    message: str = Field(min_length=1)
    allow_mutations: bool = False


def get_db():
    """Give each request its own connection; close it after the response."""
    try:
        connection = connect()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    try:
        yield connection
    finally:
        connection.close()


def get_actor_id(request: Request, db=Depends(get_db)) -> str:
    """Verify a bearer token or use an explicitly configured local dev actor."""
    authorization = request.headers.get("Authorization")
    if authorization:
        scheme, _, token = authorization.partition(" ")
        secret = os.getenv("AUTH_JWT_SECRET", "")
        if scheme.lower() != "bearer" or not token or not secret:
            raise HTTPException(status_code=401, detail="Invalid authorization")
        try:
            options = {"require": ["sub", "exp"]}
            claims = jwt.decode(token, secret, algorithms=["HS256"], options=options)
            actor_id = claims["sub"]
        except (jwt.PyJWTError, KeyError, TypeError) as exc:
            raise HTTPException(status_code=401, detail="Invalid authorization") from exc
    elif os.getenv("APP_ENV") == "development" and os.getenv("DEV_ACTOR_ID"):
        actor_id = os.environ["DEV_ACTOR_ID"]
    else:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        actor(db, actor_id)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail="Unknown or inactive actor") from exc
    return actor_id


def _origins():
    local = ["http://localhost:5173", "http://127.0.0.1:5173"] if os.getenv("APP_ENV") == "development" else []
    configured = [value.strip().rstrip("/") for value in os.getenv("FRONTEND_ORIGINS", "").split(",") if value.strip()]
    if any(not origin.startswith(("https://", "http://")) or "*" in origin for origin in configured):
        raise ValueError("FRONTEND_ORIGINS must contain explicit HTTP(S) origins")
    return list(dict.fromkeys([*local, *configured]))


@asynccontextmanager
async def lifespan(_: FastAPI):
    connection = connect()
    try:
        initialize_schema(connection)
    finally:
        connection.close()
    yield


def create_app() -> FastAPI:
    api = FastAPI(title="HandOverDesk API", version="0.1.0", lifespan=lifespan)
    api.add_middleware(
        CORSMiddleware,
        allow_origins=_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    def error(status: int, code: str, message: str, details=None):
        return JSONResponse(status_code=status, content={"code": code, "message": message, "details": details or {}})

    @api.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        code = {401: "unauthenticated", 403: "forbidden", 404: "not_found", 503: "unavailable"}.get(exc.status_code, "http_error")
        return error(exc.status_code, code, str(exc.detail))

    @api.exception_handler(RequestValidationError)
    async def request_error(_: Request, exc: RequestValidationError):
        return error(422, "validation_error", "Invalid request", {"errors": jsonable_encoder(exc.errors())})

    @api.exception_handler(incidents.NotFound)
    async def absent(_: Request, exc: incidents.NotFound):
        return error(404, "not_found", str(exc))

    @api.exception_handler(incidents.Conflict)
    async def conflict(_: Request, exc: incidents.Conflict):
        return error(409, "conflict", str(exc))

    @api.exception_handler(PermissionError)
    async def forbidden(_: Request, exc: PermissionError):
        return error(403, "forbidden", str(exc))

    @api.exception_handler(ValueError)
    async def invalid(_: Request, exc: ValueError):
        message = str(exc)
        status = 400 if message.startswith(("Malformed", "Invalid cursor", "Invalid UTC", "Date range")) else 422
        return error(status, "invalid_request" if status == 400 else "validation_error", message)

    @api.get("/health")
    def health(db=Depends(get_db)):
        try:
            db.execute("SELECT 1").fetchone()
            db.execute("SELECT rowid FROM knowledge_documents_fts LIMIT 1").fetchone()
        except Exception as exc:
            raise HTTPException(status_code=503, detail="Database or FTS5 unavailable") from exc
        return {"status": "ok", "database": "ok", "fts5": "ok"}

    @api.get("/api/v1/me")
    def me(actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return row(db.execute("SELECT id,display_name,email,role FROM users WHERE id=?", (actor_id,)))

    @api.get("/api/v1/users")
    def users(query: str | None = None, limit: int = Query(25, ge=1, le=100), actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        pattern = f"%{query.strip()}%" if query else "%"
        return rows(db.execute("SELECT id,display_name,email FROM users WHERE is_active=1 AND (display_name LIKE ? OR email LIKE ?) ORDER BY display_name,id LIMIT ?", (pattern, pattern, limit)))

    @api.get("/api/v1/departments")
    def departments(actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return rows(db.execute("SELECT code,name FROM departments WHERE is_active=1 ORDER BY name", ()))

    @api.post("/api/v1/incidents", status_code=201)
    def create_incident(body: IncidentCreate, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return incidents.create_incident(db, actor_id, body.headline, body.details, body.department_codes)

    @api.get("/api/v1/incidents")
    def search_incidents(created_from: str | None = None, created_to: str | None = None, status: str | None = None, department_code: str | None = None, owner_user_id: str | None = None, limit: int = Query(25, ge=1, le=100), cursor: str | None = None, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return incidents.search_incidents(db, actor_id, created_from=created_from, created_to=created_to, status=status, department_code=department_code, owner_user_id=owner_user_id, limit=limit, cursor=cursor)

    @api.get("/api/v1/incidents/{incident_number}")
    def get_incident(incident_number: str, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return incidents.get_incident(db, actor_id, incident_number)

    @api.get("/api/v1/incidents/{incident_number}/events")
    def incident_events(incident_number: str, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return incidents.get_incident_events(db, actor_id, incident_number)

    @api.post("/api/v1/incidents/{incident_number}/claim")
    def claim_incident(incident_number: str, body: IncidentClaim, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return incidents.claim_incident(db, incident_number, actor_id, body.owner_user_id, body.team_user_ids, body.version)

    @api.patch("/api/v1/incidents/{incident_number}")
    def update_incident(incident_number: str, body: IncidentUpdate, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        changes = body.model_dump(exclude_unset=True, exclude={"version", "reason"})
        return incidents.update_incident(db, incident_number, actor_id, body.version, reason=body.reason, **changes)

    @api.post("/api/v1/incidents/{incident_number}/close")
    def close_incident(incident_number: str, body: IncidentClose, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        supporters = [supporter.model_dump(exclude_none=True) for supporter in body.supporters]
        return incidents.close_incident(db, incident_number, actor_id, body.version, body.narrative, supporters)

    @api.get("/api/v1/analytics/summary")
    def incident_summary(start: str = Query(alias="from"), end: str = Query(alias="to"), department_code: str | None = None, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return tracker.incident_summary(db, actor_id, start, end, department_code)

    @api.get("/api/v1/analytics/timeseries")
    def incident_timeseries(start: str = Query(alias="from"), end: str = Query(alias="to"), bucket: Literal["day", "month"] = "day", department_code: str | None = None, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return tracker.incident_timeseries(db, actor_id, start, end, bucket, department_code)

    @api.get("/api/v1/analytics/people/{user_id}")
    def person_activity(user_id: str, start: str | None = Query(None, alias="from"), end: str | None = Query(None, alias="to"), actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return tracker.person_activity(db, actor_id, user_id, start, end)

    @api.get("/api/v1/knowledge")
    def search_knowledge(query: str | None = None, kind: str | None = None, module: str | None = None, department_code: str | None = None, limit: int = Query(25, ge=1, le=100), cursor: str | None = None, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return knowledge.search_knowledge(db, actor_id, query=query, kind=kind, module=module, department_code=department_code, limit=limit, cursor=cursor)

    @api.get("/api/v1/knowledge/{document_id}")
    def get_knowledge_document(document_id: int, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return knowledge.get_knowledge_document(db, actor_id, document_id)

    @api.post("/api/v1/knowledge", status_code=201)
    def save_knowledge_document(body: KnowledgeCreate, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return knowledge.save_knowledge_document(db, actor_id, **body.model_dump())

    @api.patch("/api/v1/knowledge/{document_id}")
    def update_knowledge_document(document_id: int, body: KnowledgeUpdate, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return knowledge.update_knowledge_document(db, document_id, actor_id, **body.model_dump(exclude_unset=True))

    @api.post("/api/chat")
    @api.post("/api/v1/assistant/queries", include_in_schema=False)
    def chat(body: ChatRequest, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        if not os.getenv("CREWAI_MODEL", "").strip():
            raise HTTPException(status_code=503, detail="Chat model is not configured")
        try:
            return run_prompt(body.message, connection=db, actor_id=actor_id, allow_mutations=body.allow_mutations)
        except ModuleNotFoundError as exc:
            if exc.name != "crewai":
                raise
            raise HTTPException(status_code=503, detail="CrewAI is not installed") from exc

    return api


app = create_app()
