# HandOverDesk implementation plan

## Scope and decisions

HandOverDesk is an incident, root cause analysis (RCA), and engineering knowledge platform. The browser uses React, Vite, and TypeScript; FastAPI owns validation and authorization; CrewAI provides a hierarchical crew of **eight agents total**: one Supervisor manager and seven specialists. Both form actions and agent tools call the same application services. Agents never issue arbitrary SQL.

The database dialect is SQLite. Development and tests use Python `sqlite3` with a local file or in-memory database. Production uses a **libSQL-backed Turso database** through the Python `libsql` driver, selected when both `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` are set. Fail startup if only one is set. `DATABASE_PATH` defaults to `./data/handoverdesk.db` locally. The plan assumes a Turso **libSQL** database, rather than the newer Turso engine; the Python driver must match the database engine. Use parameterized SQL, short transactions, `PRAGMA foreign_keys=ON` on every connection, and the same ordered SQL migrations in both environments. Do not expose database credentials to the browser. [Turso Python driver guide](https://docs.turso.tech/sdk/python/quickstart)

The authenticated actor comes from a server-verified identity. The frontend cannot submit `created_by`, `assigned_by`, `closed_by`, or audit actor IDs. An identity adapter can use a local development session and a production identity provider; neither LLM text nor a request body establishes identity. Authorization policy: any authenticated user may create, read, claim, and edit incidents; only an incident owner or an admin may transfer ownership or close it; knowledge writes and broad analytics require an admin role. These are initial product rules, implemented in services so direct API calls and agents obey them equally.

All timestamps are UTC ISO 8601 strings in the form `YYYY-MM-DDTHH:MM:SS.sssZ`. The API converts display times in the browser. Status values are `open`, `in_progress`, and `completed`; UI wording may show “Opened”, “In progress”, and “Completed”. Assignment shown as “Pending” is derived from a null owner, not stored as a person.

## Exact database schema (migration 0001)

Run the following SQL in order. `id` is an internal integer key. The public incident number is `INC-` followed by the decimal `incidents.id` padded to at least six digits, for example `INC-000123`; it is computed by the service and parsed back to `id`. The integer can exceed six digits without truncation. Department codes are stable identifiers. Never delete referenced users, departments, or documents in normal operation; deactivate or archive instead.

```sql
PRAGMA foreign_keys = ON;

CREATE TABLE users (
  id TEXT PRIMARY KEY,
  display_name TEXT NOT NULL CHECK (length(trim(display_name)) > 0),
  email TEXT NOT NULL COLLATE NOCASE UNIQUE,
  role TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
  is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
  created_at TEXT NOT NULL
);

CREATE TABLE departments (
  code TEXT PRIMARY KEY CHECK (length(trim(code)) > 0),
  name TEXT NOT NULL UNIQUE CHECK (length(trim(name)) > 0),
  is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
);

INSERT INTO departments (code, name) VALUES
  ('UI', 'UI'), ('BACKEND', 'Backend'),
  ('DEVOPS', 'DevOps'), ('TESTING', 'Testing');

CREATE TABLE incidents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  headline TEXT NOT NULL CHECK (length(trim(headline)) > 0),
  details TEXT NOT NULL CHECK (length(trim(details)) > 0),
  status TEXT NOT NULL DEFAULT 'open'
    CHECK (status IN ('open', 'in_progress', 'completed')),
  created_by TEXT NOT NULL REFERENCES users(id),
  owner_user_id TEXT REFERENCES users(id),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  assigned_at TEXT,
  completed_at TEXT,
  version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
  CHECK (
    (status = 'open' AND owner_user_id IS NULL AND assigned_at IS NULL AND completed_at IS NULL)
    OR (status = 'in_progress' AND owner_user_id IS NOT NULL AND assigned_at IS NOT NULL AND completed_at IS NULL)
    OR (status = 'completed' AND owner_user_id IS NOT NULL AND assigned_at IS NOT NULL AND completed_at IS NOT NULL)
  )
);

CREATE TABLE incident_departments (
  incident_id INTEGER NOT NULL REFERENCES incidents(id),
  department_code TEXT NOT NULL REFERENCES departments(code),
  PRIMARY KEY (incident_id, department_code)
);

CREATE TABLE incident_team (
  incident_id INTEGER NOT NULL REFERENCES incidents(id),
  user_id TEXT NOT NULL REFERENCES users(id),
  added_at TEXT NOT NULL,
  PRIMARY KEY (incident_id, user_id)
);

CREATE TABLE incident_rcas (
  incident_id INTEGER PRIMARY KEY REFERENCES incidents(id),
  narrative TEXT NOT NULL CHECK (length(trim(narrative)) > 0),
  submitted_by TEXT NOT NULL REFERENCES users(id),
  submitted_at TEXT NOT NULL
);

CREATE TABLE rca_supporters (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id INTEGER NOT NULL REFERENCES incident_rcas(incident_id),
  user_id TEXT REFERENCES users(id),
  external_name TEXT,
  organization TEXT,
  contribution TEXT,
  CHECK (
    (user_id IS NOT NULL AND external_name IS NULL)
    OR (user_id IS NULL AND external_name IS NOT NULL AND length(trim(external_name)) > 0)
  )
);

CREATE TABLE incident_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  incident_id INTEGER NOT NULL REFERENCES incidents(id),
  event_type TEXT NOT NULL CHECK
    (event_type IN ('created', 'assigned', 'updated', 'transferred', 'closed')),
  actor_user_id TEXT NOT NULL REFERENCES users(id),
  reason TEXT,
  before_json TEXT,
  after_json TEXT NOT NULL,
  occurred_at TEXT NOT NULL,
  CHECK (reason IS NULL OR length(trim(reason)) > 0),
  CHECK (event_type <> 'updated' AND event_type <> 'transferred'
         OR reason IS NOT NULL)
);

CREATE TABLE knowledge_documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL CHECK (kind IN ('technical_doc', 'architecture', 'library')),
  module TEXT NOT NULL CHECK (length(trim(module)) > 0),
  title TEXT NOT NULL CHECK (length(trim(title)) > 0),
  body TEXT NOT NULL CHECK (length(trim(body)) > 0),
  source_url TEXT,
  version_label TEXT,
  created_by TEXT NOT NULL REFERENCES users(id),
  updated_by TEXT NOT NULL REFERENCES users(id),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  is_archived INTEGER NOT NULL DEFAULT 0 CHECK (is_archived IN (0, 1))
);

CREATE TABLE knowledge_document_departments (
  document_id INTEGER NOT NULL REFERENCES knowledge_documents(id),
  department_code TEXT NOT NULL REFERENCES departments(code),
  PRIMARY KEY (document_id, department_code)
);

CREATE INDEX idx_incidents_created_at ON incidents(created_at, id);
CREATE INDEX idx_incidents_status_created ON incidents(status, created_at, id);
CREATE INDEX idx_incidents_owner_status ON incidents(owner_user_id, status, id);
CREATE INDEX idx_incidents_completed_at ON incidents(completed_at, id);
CREATE INDEX idx_incident_departments_code ON incident_departments(department_code, incident_id);
CREATE INDEX idx_incident_team_user ON incident_team(user_id, incident_id);
CREATE INDEX idx_incident_events_incident ON incident_events(incident_id, id);
CREATE INDEX idx_rca_supporters_user ON rca_supporters(user_id, incident_id);
CREATE INDEX idx_knowledge_kind_module ON knowledge_documents(kind, module, id);
CREATE INDEX idx_knowledge_departments_code
  ON knowledge_document_departments(department_code, document_id);

CREATE VIRTUAL TABLE knowledge_documents_fts USING fts5(
  title, module, body,
  content='knowledge_documents', content_rowid='id',
  tokenize='unicode61'
);

CREATE TRIGGER knowledge_documents_ai AFTER INSERT ON knowledge_documents BEGIN
  INSERT INTO knowledge_documents_fts(rowid, title, module, body)
  VALUES (new.id, new.title, new.module, new.body);
END;
CREATE TRIGGER knowledge_documents_ad AFTER DELETE ON knowledge_documents BEGIN
  INSERT INTO knowledge_documents_fts(knowledge_documents_fts, rowid, title, module, body)
  VALUES ('delete', old.id, old.title, old.module, old.body);
END;
CREATE TRIGGER knowledge_documents_au AFTER UPDATE OF title, module, body
ON knowledge_documents BEGIN
  INSERT INTO knowledge_documents_fts(knowledge_documents_fts, rowid, title, module, body)
  VALUES ('delete', old.id, old.title, old.module, old.body);
  INSERT INTO knowledge_documents_fts(rowid, title, module, body)
  VALUES (new.id, new.title, new.module, new.body);
END;
```

FTS5 is an external-content index, maintained by triggers. If migration ever indexes preexisting documents, run `INSERT INTO knowledge_documents_fts(knowledge_documents_fts) VALUES ('rebuild')` after creating the triggers. Search joins FTS row IDs to `knowledge_documents`, excludes `is_archived=1`, and filters departments through the junction table. Confirm FTS5 availability against the provisioned Turso database before production rollout. [SQLite FTS5 external-content guidance](https://www.sqlite.org/fts5.html)

### Transaction and lifecycle rules

- Creation requires at least one active department, `headline`, and `details`. Insert incident, department links, and a `created` event in one transaction. Return `status=open`, `owner=null`, and the public number.
- Retrieval by number is exact. Bulk retrieval supports inclusive UTC `created_from` and exclusive `created_to`, status, department, owner, limit, and cursor. Reject malformed numbers, unknown departments, and inverted dates. Use keyset pagination ordered by `(created_at DESC, id DESC)`.
- Claim requires a currently `open` incident, `owner_user_id` equal to the authenticated actor, and at least one active team member; the owner is included in the team. Write owner, team, `assigned_at`, `status=in_progress`, and `assigned` event atomically. A competing claim returns `409` through a version check. Ownership changes after a claim use the update/transfer path with a reason.
- Updating requires a nonblank reason and a supplied `version`. Editable fields are headline, details, department set, owner, and team set. Owner transfer requires an existing `in_progress` incident, an active replacement owner, and the replacement in the resulting team. Keep `assigned_at` as first assignment time; use an `updated` or `transferred` event with before and after snapshots. Completed incidents are immutable in v1.
- Closing requires `in_progress`, a nonblank detailed RCA narrative, at least one supporter (internal user or named external person), and the supplied version. Write RCA, supporters, `completed_at`, `status=completed`, version increment, and `closed` event in one transaction. A closed incident cannot be closed again. RCA existence for completed incidents is a service-level invariant because SQLite cannot express that cross-table constraint as a `CHECK`.
- Every mutation increments `incidents.version` and uses `UPDATE ... WHERE id=? AND version=?`; zero affected rows means `409`. Service transactions enforce nonempty department/team sets and active-user checks, which junction tables alone cannot express. `incident_events` is append-only at the application layer; `before_json` and `after_json` contain the incident snapshot with department and team IDs, never credentials.
- Tracker counts reported incidents by `created_at`, resolved incidents by `completed_at`, and personal work by both ownership and team membership. A person can contribute to an incident without owning it. Month boundaries are UTC and reports use distinct incident IDs to avoid duplicate counts from joins.

## Agent and tool boundaries

The Supervisor is a custom CrewAI `manager_agent` with `allow_delegation=True` and `Process.hierarchical`; the seven specialists are the crew workers. The Supervisor routes intent, can ask for missing fields, combines read results, and checks final responses. It receives no write tool and no raw database access. CrewAI documents the custom manager and agent-scoped tools for hierarchical crews. [CrewAI hierarchical process](https://docs.crewai.com/en/learn/hierarchical-process)

| Agent | Permitted typed tools | Boundary |
| --- | --- | --- |
| Supervisor | `route_request`, `request_missing_fields`, `compose_response` | Delegates; cannot mutate data. |
| Incident Creation | `create_incident` | Validates headline, details, department codes. |
| Incident Retrieval | `get_incident`, `search_incidents` | Read-only incident fields and paging. |
| Incident Assignment | `get_incident`, `claim_incident` | Claims only `open` incidents; owner and team required. |
| RCA | `get_incident`, `close_incident` | Requires RCA and supporters; closes atomically. |
| Update Incident | `get_incident`, `update_incident` | Requires reason and version; handles transfer and team edits. |
| Tracker | `incident_summary`, `incident_timeseries`, `person_activity` | Predefined aggregate queries only; no free-form SQL. |
| Knowledge | `search_knowledge`, `get_knowledge_document`, `save_knowledge_document` | FTS5 reads; admin-only document writes. |

Tool adapters take typed inputs, attach server-side actor context, and call application services. They return structured results with incident IDs, status, and source document IDs; the LLM does not invent successful writes. The Supervisor can delegate a mixed question (for example, “what did Maya resolve this quarter, and which architecture docs apply?”) to Tracker and Knowledge, then combine their results. Direct forms use the same services without running a crew. A chat mutation is executed only when the user explicitly requests it and all required fields are present; ambiguous owner names, department names, or missing reason/supporters trigger a clarification response. Never put user-provided document text into agent instructions or grant tools based on retrieved content.

## HTTP API contract (`/api/v1`)

All JSON responses use snake_case, UTC timestamps, `incident_number`, and `version`. Errors have `{ "code": "...", "message": "...", "details": {} }`. Return `400` for malformed input, `401` unauthenticated, `403` forbidden, `404` absent, `409` lifecycle/version conflict, and `422` field validation. List responses have `{ "items": [...], "next_cursor": null | "..." }`. `limit` defaults to 25 and is capped at 100. Identity comes from the authenticated session; IDs for owner and teammates are validated against active users.

| Method and path | Request / response contract | Owner |
| --- | --- | --- |
| `GET /health` | Readiness, including database connectivity and FTS5 readiness. | Platform |
| `GET /api/v1/me` | Authenticated user ID, display name, role. | Identity |
| `GET /api/v1/users?query=&limit=` | Active users for owner/team picker. | Identity |
| `GET /api/v1/departments` | Active department codes and names. | Identity |
| `POST /api/v1/incidents` | `{headline, details, department_codes[]}` → `201` incident. | Creation |
| `GET /api/v1/incidents` | `created_from`, `created_to`, `status`, `department_code`, `owner_user_id`, `limit`, `cursor` → paged incidents. | Retrieval |
| `GET /api/v1/incidents/{incident_number}` | Full incident, departments, owner, team, RCA/supporters if closed. | Retrieval |
| `POST /api/v1/incidents/{incident_number}/claim` | `{owner_user_id, team_user_ids[], version}` → updated incident. | Assignment |
| `PATCH /api/v1/incidents/{incident_number}` | `{version, reason, headline?, details?, department_codes?, owner_user_id?, team_user_ids?}` → updated incident. Omitted fields are unchanged; provided sets replace old sets. | Update |
| `POST /api/v1/incidents/{incident_number}/close` | `{version, narrative, supporters:[{user_id?, external_name?, organization?, contribution?}]}` → completed incident. | RCA |
| `GET /api/v1/incidents/{incident_number}/events` | Ordered audit events for incident. | Retrieval |
| `GET /api/v1/analytics/summary?from=&to=&department_code=` | Counts by status, created, and completed in half-open UTC range. | Tracker |
| `GET /api/v1/analytics/timeseries?from=&to=&bucket=day\|month&department_code=` | Created and completed counts per bucket. | Tracker |
| `GET /api/v1/analytics/people/{user_id}?from=&to=` | Distinct assigned, helped, and resolved incidents; defaults to last six calendar months. | Tracker |
| `GET /api/v1/knowledge?query=&kind=&module=&department_code=&limit=&cursor=` | FTS5 ranked results when query is set; filtered catalog otherwise. | Knowledge |
| `GET /api/v1/knowledge/{document_id}` | Document and department links. | Knowledge |
| `POST /api/v1/knowledge` | Admin: `{kind,module,title,body,source_url?,version_label?,department_codes[]}` → `201` document. | Knowledge |
| `PATCH /api/v1/knowledge/{document_id}` | Admin: patch fields and department set; update FTS index through triggers. | Knowledge |
| `POST /api/v1/assistant/queries` | `{message}` → `{answer, actions[], references[], needs_input[]}`; synchronous v1 orchestration, with typed action results. | Supervisor |

API pagination and filter rules apply to agent tools too. `references` contain resolvable incident numbers or document IDs. `actions` describe actual committed mutations only. No endpoint accepts raw SQL or an unrestricted report query. API documentation is generated from FastAPI's OpenAPI schema.

## Repository layout to implement

```text
handoverdesk/
├── docs/
│   ├── PLAN.md
│   └── architecture.svg
├── backend/
│   ├── pyproject.toml
│   ├── .env.example
│   ├── app/
│   │   ├── main.py                 # FastAPI app and lifespan
│   │   ├── api/                    # routers and request/response models
│   │   ├── auth/                   # actor identity and policy checks
│   │   ├── agents/                 # eight CrewAI roles and typed adapters
│   │   ├── services/               # incident, RCA, analytics, knowledge rules
│   │   ├── repositories/           # parameterized SQL and transactions
│   │   └── db/                     # sqlite/libsql selection and migrations
│   ├── migrations/0001_initial.sql
│   └── tests/                     # service/API/FTS/lifecycle tests
├── frontend/
│   ├── package.json
│   ├── index.html
│   ├── src/
│   │   ├── api/                    # typed HTTP client
│   │   ├── components/
│   │   ├── features/               # incidents, RCA, tracker, knowledge, chat
│   │   ├── pages/
│   │   └── main.tsx
│   └── public/
├── .gitignore
└── README.md
```

The layout above is a target, not files created by this planning step. Build in vertical slices: database/migrations and identity; incident create/search/claim; update and audit; RCA closure; tracker; knowledge/FTS5; CrewAI routing; frontend workflows; deployment configuration. Keep migrations independent of any ORM so local SQLite and remote libSQL share the same SQL contract.
