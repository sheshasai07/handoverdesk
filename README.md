# HandOverDesk

FastAPI, React/Vite/TypeScript, and remote Turso libSQL with FTS5. The workspace has seven form-based sections that call database services directly, plus a separate Chat interface. Chat uses a CrewAI Supervisor and seven specialists through OpenRouter; every agent has one scoped `table_crud` tool backed by the same services. Section operations never invoke agents or a language model.

| Section | Matching chat specialist | Workflow |
| --- | --- | --- |
| Incident creation | Incident Creation | Create incidents; list only the signed-in user's submissions; show saved details on the right. |
| Incident retrieval | Incident Retrieval | Search all incidents by number, short description, UTC date range, department, and status. |
| Incident assignment | Incident Assignment | Assign an unowned open/pending incident to an active owner and response team. |
| Root cause analysis | RCA | Submit the narrative and internal/external supporters, complete the incident, and publish its RCA document. |
| Update incident | Update Incident | Change details, departments, priority, status, owner/team with a reason and current version. |
| Tracker | Tracker | Shared summary, time-series, and person-activity reports. |
| Knowledge | Knowledge | Search/read the shared catalog, open a specific document, and add documentation. |

Everyone has all seven sections. Admins additionally have **Database access**, a read-only paginated application-table monitor that excludes password hashes. Record changes still enforce ownership: only an owner/admin can modify an assigned incident or complete its RCA; a submitter may edit an unassigned incident. Knowledge edits require author/admin. Completed incidents remain immutable.

Incident creation accepts multiple UI/Testing/DevOps/Backend/custom departments, a short description, detailed description, and priority 1 High / 2 Medium / 3 Low. The server generates a unique random number, UTC creation time, authenticated submitting username, and initial Open status. Assignment, Pending, and Completed are later states. A UUID submission key makes retries duplicate-safe. The complete returned record appears on the right; the left history always contains only that user's creations, including for an admin.

## Start the backend (PowerShell)

Use Python 3.11+ and a remote Turso **libSQL** database. From the repository root:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[agents]"
Copy-Item .env.example .env
```

Set `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, and a persistent random `AUTH_JWT_SECRET` in `backend/.env`. Set `APP_ENV=development` for local frontend origins. Environment variables override `.env`. Keep credentials untracked. No local database file or fallback is supported.

```powershell
.\.venv\Scripts\python.exe -m app.db.seed_users
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

Seeding explicitly provisions 10 named PoC accounts with individually salted password hashes and password `welcome@1`; reruns preserve existing accounts. The login shortcuts are **Demo admin — Aarav Mehta** (`aarav.mehta`) and **Demo user — Maya Rao** (`maya.rao`). Both use normal password authentication. The issued session lasts eight hours in the signed-in browser tab. The database token never goes to the browser.

The API applies ordered SQL migrations on startup; you can also run `python -m app.db.init_db`. Existing incidents, audit data, document requests, and RCA links are retained. Migration `0006_knowledge_uploads.sql` adds KB metadata and original-file storage without changing existing incident data.

## Start the frontend

In a second terminal, use Node.js 22+:

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` to `http://127.0.0.1:8000`; use `DEV_API_TARGET` to select another backend. Start the API before signing in. The frontend does not poll `/health`. API documentation is available at `http://127.0.0.1:8000/docs`.

```powershell
npm run build
```

The build type-checks the client and writes `frontend/dist/`. For separate production hosting, set `VITE_API_BASE_URL` at build time and allow the exact frontend origin in backend `FRONTEND_ORIGINS`. Use HTTPS and a stable signing secret. The shared password and visible demo shortcuts are intentional PoC features.

## Verification

Backend service tests use isolated `sqlite3.connect(":memory:")` connections with Turso credentials overridden to empty. From `backend/`, run `python -m pip install -e ".[test]"` followed by `python -m pytest tests`. Never point tests at a database file or live Turso. See [backend notes](backend/README.md), [frontend notes](frontend/README.md), and [architecture](docs/PLAN.md).

## Browse and upload knowledge

Incident Retrieval, Assignment, RCA, and Updates load their incident lists automatically when opened. Search/date/department/status controls are optional and collapsed initially. **Show all / reset** clears active filters; pagination keeps the applied filters. Creation keeps its personal submission list and supports searching or showing all of your creations. Knowledge opens the catalog automatically, newest first, with optional filters and a reset control.

Admins have **Knowledge → Upload KB**. Enter a KB name, document author's name, department(s), and a PDF/DOCX/TXT/MD/CSV/JSON/LOG file up to 5 MB. The server records the authenticated submitter and UTC submission time. Original file bytes and metadata are saved together in Turso; no local document files are created. Members can browse and download uploaded knowledge documents but cannot upload files. Existing written-document creation remains available.

Uploaded files are stored unchanged, without converting their content to text. PDF files (including scanned documents) use the browser document viewer, DOCX uses an in-app formatted preview, and text formats open as their original files. Preview and download require sign-in. Uploaded entries can be searched by KB name or filename; written notes retain content search. Existing knowledge entries receive metadata from their original creator/time. Install updated backend dependencies with `python -m pip install -e .`, then restart the API to apply pending migrations.

Migration `0007_original_document_previews.sql` removes the previous extracted-text copies and their search-index tokens for uploaded entries while keeping all original files and metadata. Written documents and RCAs remain unchanged. No PDF extraction dependency is required. DOCX preview runs locally in the browser; files are not sent to an external document viewer.

## Retrieval performance

Incident lists request small summaries; full descriptions, RCA, and supporters load when an incident is opened. Incident relationships and Knowledge metadata are returned by one data statement, including ordered departments, teams, RCA/supporters, authors, and attachment metadata. Including fresh actor validation, incident lists/details and Knowledge lists/details each use two SELECTs. Memory-only verification reduced incident detail from 7 to 2 statements and a 25-document Knowledge page from 127 to 2. The normal admin table page also uses two statements with startup-cached schema metadata.

The API reuses a small pool of exclusively borrowed remote Turso connections, rolls back unfinished transactions before reuse, and rechecks active identity on each HTTP request. It does not create a local replica or cache incident records. Large JSON responses are compressed; original document files bypass compression. `Server-Timing` and `X-DB-Queries` response headers help distinguish application/DB execution time and query count. Restart the backend to activate these changes when not using automatic reload. No database migration is required for this optimization.

## Chat and Supervisor

Chat is available to members and admins alongside all existing sections. Set `OPENROUTER_API_KEY` in `backend/.env`; `CREWAI_MODEL` defaults to `meta/muse-ember-1.1:free`, with streaming, a 2000-token output budget, and medium reasoning effort. The key stays on the backend. The base install without `[agents]` still supports all direct sections.

The Supervisor classifies the current request and session history, answers greetings naturally, declines unrelated questions, and delegates work to the relevant specialists. Only selected specialists run. Their scoped CRUD tools enforce the same identity, ownership, version, and transaction rules as the forms. Enable **Allow requested changes** when asking Chat to save a change. Actual committed incident creation returns every saved field in plain text.

The right-hand live activity panel displays real routing, model activity, public agent responses, and bounded tool inputs/results. Private model reasoning is never displayed. OpenRouter's opaque `reasoning_details` are replayed unmodified during a single agent's tool loop. Responses use SSE at `POST /api/chat`; nonstreaming JSON clients can send `stream: false`. No conversation is stored in Turso. The signed-in browser tab retains bounded completed text turns, clears them on logout/expiry/new login, and offers **New conversation**. Attachments are current-request only: images, WAV/MP3 audio, PDF, and UTF-8 text files; no video. Up to four files, 5 MB each and 10 MB total. Chat attachments are distinct from admin KB uploads, which retain originals in Turso.

No schema migration is required for restoring Chat or moving module routes directly to services. Restart the backend and frontend to load these changes.

Incident clicks immediately select the row and show a loading state in the detail pane; small screens scroll to that pane. Selecting another incident cancels the previous detail/audit request. A failed or stalled read shows an error and retry control instead of leaving the selection placeholder unchanged. JSON reads time out after 20 seconds, and simultaneous identical reads share one in-flight request; completed records are not cached.
