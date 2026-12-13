# HandOverDesk architecture

The application has two paths: sections use React → authenticated FastAPI → transactional services → remote Turso libSQL. Chat uses React SSE → Supervisor routing → selected CrewAI specialists → one scoped CRUD tool each → the same services and Turso.

## Sections and agents

| Module ID | Section / specialist | Operations |
| --- | --- | --- |
| creation | Incident Creation | Create; read only actor-created incidents. |
| retrieval | Incident Retrieval | Search/read all incidents and their activity. |
| assignment | Incident Assignment | Read incidents; assign unowned records to an active owner/team. |
| rca | RCA | Read incidents/knowledge; close through authored RCA and supporters. |
| updates | Update Incident | Read incidents; update with a reason and current version. |
| tracker | Tracker | Predefined summary, time-series, and person reports. |
| knowledge | Knowledge | Catalog search/read, document creation, author/admin update/archive, exact document requests. |

Every signed-in user has all sections. Only the separate Database access view requires admin. Creation history is always personal, even for an admin. Retrieval is global and supports short-description substring matching, date ranges, department, status, owner and exact number lookup. Write ownership checks remain enforced: assigned incidents require owner/admin for updates or closure; unassigned edits require submitter/admin. Initial assignment may choose any active owner, included in the response team.

## Direct sections and Chat agents

Section routes select services directly; `app/api/models.py` validates their inputs. `/api/v1/modules` exposes seven section IDs and labels. These routes do not import CrewAI or invoke a provider.

Chat alone uses `app/agents/chat.py`: an OpenRouter-powered Supervisor classifies intent and selects one to three specialists. A sequential CrewAI crew executes those specialists and a final Supervisor composition. All eight agents carry one `table_crud` tool, with server-enforced scopes in `tools.py`; framework delegation is disabled so no extra tools are injected. Scope-aware greetings avoid irrelevant incident questions. Unrelated topics are declined. Explicit current write intent and `allow_mutations` are required for writes, in addition to normal service authorization. Private reasoning is never exposed.

Chat supports streaming public answers, right-side actual agent/tool activity, current-request text/image/audio/PDF/file inputs without video, and bounded completed text history in the signed-in browser session. No conversation is stored in Turso. OpenRouter defaults to `meta/muse-ember-1.1:free`, 2000 output tokens, medium reasoning. Opaque reasoning details are retained for each tool loop only. Agent dependencies are lazy-loaded; only Chat requires `[agents]` and `OPENROUTER_API_KEY`.

## Incident workflow

Creation validates multiple standard/custom departments, short and detailed descriptions, and priority 1 High / 2 Medium / 3 Low. It generates a unique random `INC-` number, UTC timestamp, signed-in submitter, and initial Open status. The API returns the full committed record and creation history is actor-filtered server-side, independent of client filters. UUID request keys make retries idempotent.

Statuses are open, assigned, pending, completed. Assignment atomically records owner/team/time. Updates require a reason and version and append before/after audit snapshots. RCA closure requires narrative and internal/external supporters and transactionally publishes a linked knowledge document. Completed incidents are immutable. Retrieval supports literal, case-insensitive short-description substring matching with SQL wildcard escaping. Pagination and half-open UTC ranges are parameterized.

## Data and identity

Development and production use remote Turso libSQL with FTS5; there is no local database fallback. Migrations in `backend/migrations/` are the schema source of truth, preserving historical records, sequential legacy numbers, audit snapshots, password hashes, RCA document links, and document request records. Credential columns are excluded from admin table queries. Shared catalog reads do not use the former per-member document visibility restriction; author/admin checks still protect edits.

Username/email and password login issues eight-hour signed sessions. Browser session storage holds the application token and bounded chat text for the tab; database credentials remain backend-only. Each route rechecks active identity and supplies the actor server-side. The demo provisioner creates ten named PoC accounts with salted password hashes and password `welcome@1`.

## Verification and deployment

Run `npm run build` in `frontend/` for TypeScript and production assets. Database checks must override Turso credentials and use `sqlite3.connect(":memory:")`, never a live URL or database file. No test files are retained by request. Configure exact frontend origins, HTTPS, stable `AUTH_JWT_SECRET`, and remote Turso credentials for deployment. Direct sections work without model credentials; Chat requires OpenRouter configuration and the optional agent dependencies.

## Knowledge uploads and browse-first lists

Migration 0006 retains original uploaded documents in Turso BLOB rows, separate from searchable filename metadata. KB name, written-by author, authenticated submitter, and UTC submission timestamp live on the knowledge row. Upload is admin-only; catalog reads/downloads are authenticated and shared. Original file, KB metadata, and department links are one transaction. Admin database inspection excludes attachment bytes.

Every incident section loads an unfiltered paginated list initially; Creation remains actor-created only. Knowledge opens the newest-first catalog immediately. Search and filters are optional, with explicit reset/show-all controls and pagination bound to applied filters. Original files are validated without text extraction, and previews use native PDF display or local formatted DOCX rendering; no model calls or local document files are needed.

Migration 0007 removes only the former extracted-text copy for uploaded records, leaving their BLOBs and metadata intact. Public uploaded-record bodies are empty; the legacy database body holds only the filename. Written documents and authored RCAs retain text content. PDF and text previews use authenticated original-file Blob URLs; DOCX is rendered in the browser with docx-preview, without external document services.

## Remote-read performance

Page hydration is batched and browser lists use explicit summary projections, avoiding per-incident network queries and unnecessary RCA/body transfer. Full record/audit APIs remain available. A bounded exclusive connection pool reuses only clean remote handles and clears request-scoped actor caches between users/requests. Admin table schema is cached at application startup; page data and totals share a statement. No incident data cache or local database is introduced. JSON compression skips original-file downloads, and timing/query-count headers support further diagnosis.
