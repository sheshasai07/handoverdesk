"""HandOverDesk HTTP API. Run from backend/ with: uvicorn main:app --reload."""

import os
from time import perf_counter
from urllib.parse import quote
from contextlib import asynccontextmanager
from typing import Literal

import jwt
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.agents.models import ChatRequest
from app.api.models import LoginBody, IncidentCreate, IncidentClaim, IncidentUpdate, IncidentClose, KnowledgeCreate, KnowledgeUpdate, KnowledgeRequest, KnowledgeUpload
from app.auth.login import login as password_login
from app.db.connection import connect, initialize_schema
from app.db.pool import ConnectionPool
from app.services import incidents, knowledge, tracker, admin
from app.services.common import actor, row, rows


class JsonCompressionMiddleware(GZipMiddleware):
    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/api/") and not scope["path"].endswith("/file") and scope["path"] not in ("/api/chat", "/api/v1/assistant/queries"):
            await super().__call__(scope, receive, send)
        else:
            await self.app(scope, receive, send)


IncidentModule = Literal["creation", "retrieval", "assignment", "rca", "updates"]


def get_db(request: Request):
    """Exclusively borrow a remote connection and return it clean after the request."""
    try:
        connection = request.app.state.db_pool.acquire()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    try:
        request.state.db_lease = connection
        yield connection
    finally:
        request.app.state.db_pool.release(connection)


def get_actor_id(request: Request, db=Depends(get_db)) -> str:
    """Verify an application session and recheck that its user is active."""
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
    else:
        raise HTTPException(status_code=401, detail="Authentication required")
    try:
        actor(db, actor_id)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail="Unknown or inactive actor") from exc
    return actor_id


def get_chat_actor(request: Request):
    # Release the authentication lease before the long-running chat worker starts.
    try:
        lease = request.app.state.db_pool.acquire()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    try:
        request.state.db_lease = lease
        return get_actor_id(request, db=lease)
    finally:
        request.app.state.db_pool.release(lease)


def _origins():
    local = ["http://localhost:5173", "http://127.0.0.1:5173"] if os.getenv("APP_ENV") == "development" else []
    configured = [value.strip().rstrip("/") for value in os.getenv("FRONTEND_ORIGINS", "").split(",") if value.strip()]
    if any(not origin.startswith(("https://", "http://")) or "*" in origin for origin in configured):
        raise ValueError("FRONTEND_ORIGINS must contain explicit HTTP(S) origins")
    return list(dict.fromkeys([*local, *configured]))


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool = _.state.db_pool
    try:
        connection = pool.acquire()
        try:
            initialize_schema(connection)
            _.state.admin_columns = admin.schema_columns(connection)
        finally:
            pool.release(connection)
        yield
    finally:
        pool.close()


def create_app() -> FastAPI:
    api = FastAPI(title="HandOverDesk API", version="0.1.0", lifespan=lifespan)
    api.state.db_pool = ConnectionPool(factory=connect)
    api.state.admin_columns = {}

    @api.middleware("http")
    async def request_timing(request: Request, call_next):
        started = perf_counter()
        response = await call_next(request)
        elapsed = (perf_counter() - started) * 1000
        lease = getattr(request.state, "db_lease", None)
        response.headers["Server-Timing"] = f"app;dur={elapsed:.1f}" + (f", db;dur={lease.db_ms:.1f}" if lease else "")
        if lease is not None:
            response.headers["X-DB-Queries"] = str(lease.queries)
        return response
    api.add_middleware(
        CORSMiddleware,
        allow_origins=_origins(),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    api.add_middleware(JsonCompressionMiddleware, minimum_size=1500, compresslevel=5)

    def error(status: int, code: str, message: str, details=None):
        return JSONResponse(status_code=status, content={"code": code, "message": message, "details": details or {}})

    @api.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        code = {401: "unauthenticated", 403: "forbidden", 404: "not_found", 503: "unavailable"}.get(exc.status_code, "http_error")
        return error(exc.status_code, code, str(exc.detail))

    @api.exception_handler(RequestValidationError)
    async def request_error(request: Request, exc: RequestValidationError):
        errors = exc.errors()
        if request.url.path.endswith("/knowledge/uploads") or request.url.path in ("/api/chat", "/api/v1/assistant/queries"):
            for item in errors:
                item.pop("input", None)
        return error(422, "validation_error", "Invalid request", {"errors": jsonable_encoder(errors)})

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

    @api.post("/api/v1/auth/login")
    def login(body: LoginBody, db=Depends(get_db)):
        try:
            session = password_login(db, body.username, body.password)
        except PermissionError as exc:
            raise HTTPException(status_code=401, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail="Login is not configured") from exc
        return JSONResponse(content=session, headers={"Cache-Control": "no-store"})

    @api.get("/api/v1/users")
    def users(query: str | None = None, limit: int = Query(25, ge=1, le=100), actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        pattern = f"%{query.strip()}%" if query else "%"
        return rows(db.execute("SELECT id,display_name,email FROM users WHERE is_active=1 AND (display_name LIKE ? OR email LIKE ?) ORDER BY display_name,id LIMIT ?", (pattern, pattern, limit)))

    @api.get("/api/v1/departments")
    def departments(actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return rows(db.execute("SELECT code,name FROM departments WHERE is_active=1 ORDER BY name", ()))

    @api.post("/api/v1/incidents", status_code=201)
    def create_incident(body: IncidentCreate, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return incidents.create_incident(db, actor_id, **body.model_dump())

    @api.get("/api/v1/admin/tables")
    def admin_tables(actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return admin.list_tables(db, actor_id)

    @api.get("/api/v1/admin/tables/{name}")
    def admin_table(name: str, limit: int = Query(25, ge=1, le=100), offset: int = Query(0, ge=0), actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return admin.read_table(db, actor_id, name, limit=limit, offset=offset, columns=api.state.admin_columns.get(name))

    @api.get("/api/v1/incidents")
    def search_incidents(summary: bool = False, query: str | None = Query(None, max_length=300), created_from: str | None = None, created_to: str | None = None, status: str | None = None, department_code: str | None = None, owner_user_id: str | None = None, limit: int = Query(25, ge=1, le=100), cursor: str | None = None, module: IncidentModule = "retrieval", actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return incidents.search_incidents(db, actor_id, summary=summary, query=query, created_from=created_from, created_to=created_to, status=status, department_code=department_code, owner_user_id=owner_user_id, limit=limit, cursor=cursor, personal=module == "creation", relationship="created" if module == "creation" else "all")

    @api.get("/api/v1/incidents/{incident_number}")
    def get_incident(incident_number: str, module: IncidentModule = "retrieval", actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        incident = incidents.get_incident(db, actor_id, incident_number)
        if module == "creation" and incident["created_by"] != actor_id:
            raise incidents.NotFound("Incident not found")
        return incident

    @api.get("/api/v1/incidents/{incident_number}/events")
    def incident_events(incident_number: str, summary: bool = False, module: IncidentModule = "retrieval", actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        if module == "creation":
            creator = db.execute("SELECT created_by FROM incidents WHERE incident_number=?", (incident_number,)).fetchone()
            if creator is None or creator[0] != actor_id:
                raise incidents.NotFound("Incident not found")
        return incidents.get_incident_events(db, actor_id, incident_number, summary=summary)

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

    @api.post("/api/v1/knowledge/uploads", status_code=201)
    def upload_knowledge(body: KnowledgeUpload, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        actor(db, actor_id, admin=True)
        return knowledge.save_knowledge_document(db, actor_id, **{
            "kind":"technical_doc", "module":"knowledge_base", "title":body.kb_name,
            "kb_name":body.kb_name, "written_by":body.written_by, "body":"",
            "department_codes":body.department_codes, "attachment":{"filename":body.filename,"data":body.data},
        })

    @api.get("/api/v1/knowledge/{document_id}/file")
    def download_knowledge(document_id: int, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        attachment = knowledge.get_knowledge_file(db, actor_id, document_id)
        return Response(content=bytes(attachment["content"]), media_type=attachment["content_type"], headers={
            "Content-Disposition":"attachment; filename*=UTF-8''" + quote(attachment["filename"], safe=""),
            "X-Content-Type-Options":"nosniff", "Cache-Control":"private, no-store",
        })

    @api.post("/api/v1/knowledge", status_code=201)
    def save_knowledge_document(body: KnowledgeCreate, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        return knowledge.save_knowledge_document(db, actor_id, **body.model_dump())

    @api.patch("/api/v1/knowledge/{document_id}")
    def update_knowledge_document(document_id: int, body: KnowledgeUpdate, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        result = knowledge.update_knowledge_document(db, document_id, actor_id, **body.model_dump(exclude_unset=True))
        return result if result is not None else {"id":document_id,"archived":True}

    @api.post("/api/v1/knowledge/requests")
    def request_document(body: KnowledgeRequest, actor_id: str = Depends(get_actor_id), db=Depends(get_db)):
        data = body.model_dump(exclude_none=True)
        data["request_text"] = "Knowledge section request: " + (f"DOC-{body.document_id}" if body.document_id is not None else (body.title or ""))
        return knowledge.request_knowledge_document(db, actor_id, **data)

    @api.get("/api/v1/modules")
    def modules(actor_id: str = Depends(get_actor_id)):
        return [{"module":module,"label":label} for module,label in {"creation":"Incident creation","retrieval":"Incident retrieval","assignment":"Incident assignment","rca":"Root cause analysis","updates":"Update incident","tracker":"Tracker","knowledge":"Knowledge"}.items()]

    @api.post("/api/chat")
    @api.post("/api/v1/assistant/queries", include_in_schema=False)
    def chat(body: ChatRequest, request: Request, actor_id: str = Depends(get_chat_actor)):
        if not os.getenv("OPENROUTER_API_KEY", "").strip():
            raise HTTPException(status_code=503, detail="Set OPENROUTER_API_KEY in backend/.env to enable Chat")
        try:
            from app.agents.openrouter import OpenRouterError
            from app.agents.chat import run_chat
            if body.stream:
                from app.agents.streaming import stream_chat
                return StreamingResponse(stream_chat(body, actor_id=actor_id, pool=request.app.state.db_pool), media_type="text/event-stream", headers={"Cache-Control":"no-cache, no-transform","X-Accel-Buffering":"no"})
            lease = request.app.state.db_pool.acquire()
            try:
                return run_chat(body, connection=lease, actor_id=actor_id)
            except OpenRouterError as exc:
                raise HTTPException(status_code=502, detail=str(exc)) from exc
            finally:
                request.app.state.db_pool.release(lease)
        except ModuleNotFoundError as exc:
            if exc.name not in ("crewai", "requests"):
                raise
            raise HTTPException(status_code=503, detail="Install backend chat dependencies with pip install -e .[agents]") from exc

    return api


app = create_app()
