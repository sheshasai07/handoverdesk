# Backend

FastAPI section routes validate typed requests in `app/api/models.py` and invoke transactional services directly. Chat alone loads CrewAI: a Supervisor selects relevant specialists, which use the same services through one scoped `table_crud` tool per agent. Section operations have no CrewAI import, model, prompt, or streaming overhead.

Run from this directory:

```powershell
python -m pip install -e ".[agents]"
python -m app.db.init_db
python -m app.db.seed_users
uvicorn main:app --reload
```

Configure the remote `TURSO_DATABASE_URL=libsql://...`, `TURSO_AUTH_TOKEN`, `AUTH_JWT_SECRET`, and local `APP_ENV=development` in `.env`. Missing/invalid Turso settings fail rather than creating a local database. Seeding is an explicit PoC operation; startup applies migrations but never seeds automatically. Password login is `POST /api/v1/auth/login` and issues an eight-hour signed session. Every request rechecks active identity; clients cannot supply actor identity in form content.

## Section routing

- `GET /api/v1/modules` lists the seven section IDs and labels.
- `POST /api/v1/incidents` validates the creation form and calls the incident creation service. `GET /api/v1/incidents?module=creation` always forces the actor's own created records. Creation detail/event reads also reject another user's creations, including for admins.
- Incident list/detail/event endpoints accept `module=creation|retrieval|assignment|rca|updates`, defaulting to retrieval. Reads call incident services directly. Retrieval sees all incidents. Its `query` filter is a literal, case-insensitive substring of the short description, with SQL wildcard characters escaped. Date filters are half-open UTC ranges; department, status, owner, cursor, and limit filters can be combined.
- `POST /api/v1/incidents/{number}/claim` calls the assignment service; the resolution assignee and response team must be explicitly provided, the assignee must be an active team member, and the incident must be unowned/open or pending. Neither the creator nor the submitting actor is used as an assignment default. Assignment preserves `created_by`; subsequent owner changes use Update Incident.
- `PATCH /api/v1/incidents/{number}` calls the incident update service with a version and reason. Assigned records require owner/admin; unassigned records require submitter/admin. Owner transfers preserve the team invariant.
- `POST /api/v1/incidents/{number}/close` calls the RCA closure service. It requires current owner/admin, a narrative and supporters, and publishes a linked knowledge document in the same transaction.
- `/api/v1/analytics/summary`, `/timeseries`, and `/people/{id}` call tracker services and are available to signed-in users.
- Knowledge list/detail/create/update/request endpoints call knowledge services. All users can read the catalog and add documents; editing/archiving requires author/admin. `POST /api/v1/knowledge/requests` opens one DOC-ID/exact title and retains its request record.
- `/api/v1/admin/tables` and `/tables/{name}` require admin and expose only allowlisted application tables, without password hashes. Database browsing is separate from Chat agents.

No raw SQL, arbitrary agent name, prompt, provider reasoning, or bearer-token entry is accepted as a workflow form. Successful writes return canonical database records. Version conflicts return 409; invalid forms return 422; unauthorized edits return 403. Form UUID request IDs prevent repeated incident submissions from duplicating records.

Historical SQL migrations and access-request records remain intact. Run service tests from `backend/` with `python -m pip install -e ".[test]"` and `python -m pytest tests`. The pytest fixture uses `:memory:` SQLite only, with `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` explicitly empty; never use a file or live Turso for checks.

## Uploaded knowledge bases

Migration `0006_knowledge_uploads.sql` adds KB name, written-by author, submitted-by identity, submission time, and a separate `knowledge_attachments` table containing original bytes. Existing entries are backfilled; new RCA documents and written entries also populate the metadata. `GET` catalog payloads include file metadata but never its binary content.

Admin-only `POST /api/v1/knowledge/uploads` accepts `{kb_name, written_by, department_codes, filename, data}` with strict base64 file data. Identity and timestamp are derived server-side; forged submitter/date fields are rejected. The route invokes the upload service directly. Supported files are PDF, DOCX, TXT, MD, CSV, JSON, and LOG up to 5 MB. Validation checks filename, size, file signature, and DOCX container structure without extracting text. Scanned/image-only PDFs are accepted. No filesystem document storage is used.

The metadata row, department links, filename search index, and original attachment commit atomically. `GET /api/v1/knowledge/{id}/file` returns the original file to an authenticated reader as an attachment, with no-sniff and private/no-store headers. Archived documents cannot be downloaded. Admin inspection shows attachment metadata and omits the binary content column.

Unfiltered catalog reads list newest records first, with cursor pagination. Search accepts ordinary words as safe FTS prefix terms. Incident section lists return all lifecycle statuses when no filter is provided; Creation still forces actor-created records. Tests and document fixtures must remain in memory.

Uploads now preserve the original file only; there is no PDF/DOCX/text extraction step. The required legacy `body` column contains the filename for uploaded records, and public JSON returns an empty body for them. Search indexes the KB name/filename rather than file contents. Migration 0007 replaces old extracted copies with filename metadata and clears the obsolete full-text tokens through the existing update trigger. It preserves attachment bytes, author/submission metadata, written notes, and RCA text. Editing an uploaded attachment through the text-body field is rejected; metadata edits remain supported.

## Query and connection performance

`app/db/pool.py` holds at most six exclusive remote connection leases. Idle handles expire after five seconds; failures discard the handle, unfinished transactions are rolled back, and shutdown closes idle/returned handles. Actor validation is cached only inside one lease/request and is cleared before returning it. Account changes are therefore visible to the next HTTP request; no identity/role cache crosses requests.

Incident lists and details use a single parameterized data statement with ordered JSON relationship projections. There is no extra ID lookup or per-relationship remote round trip. Lists use `summary=true` to omit large descriptions/RCA/supporters. Knowledge lists and details join authors and attachment metadata and project ordered departments in the same statement; file bytes are never selected for catalog/detail reads. Including fresh active-actor validation, incident and Knowledge lists/details each use two SELECTs. A 25-document memory-only comparison reduced Knowledge from 127 to two statements, and incident detail from seven to two, preserving complete record payloads, filters, pagination, and original files. These are query counts, not live latency measurements. Audit history loads separately after incident details.

Admin schema columns are discovered in one startup query and passed to table reads. A scalar count subquery returns rows and total in one data statement without materializing all large row values in a window function. Empty/out-of-range pages retain a count fallback. Password hashes and attachment bytes remain excluded. Browser table cells collapse large JSON/text values without removing their content.

JSON-only gzip compression skips original document downloads. `Server-Timing` contains total application and DB execute durations; `X-DB-Queries` counts lease execute calls (not startup/connection setup). Query budgets, transaction cleanup, connection reuse/expiry, shutdown races, lifecycle records, and request-by-request permission changes were verified with memory-only databases. These counts are not live network latency measurements.

## Chat-only agents

`POST /api/chat` (alias `/api/v1/assistant/queries`) accepts `{message, history, attachments, allow_mutations, stream}`. Authenticate with the normal application session. Chat acquires and releases a short authentication lease before its worker borrows an exclusive connection. The worker owns that lease until completion/cancellation. SSE bypasses JSON compression and emits start, trace, answer_start, delta, result, error, done, and keep-alive events. A canonical result contains answer/actions/references/needs_input. JSON response mode uses `stream: false`.

Install `[agents]` and set backend-only `OPENROUTER_API_KEY`. Optional `CREWAI_MODEL=meta/muse-ember-1.1:free`, `OPENROUTER_MAX_TOKENS=2000`, and `OPENROUTER_REASONING_EFFORT=medium` configure the native OpenRouter transport. It uses streamed native tool calls and preserves opaque reasoning details across each model's tool loop, without emitting them to the browser. No OpenAI key is required. Missing Chat configuration does not affect section CRUD.

`agents/chat.py` performs structured Supervisor routing before a sequential CrewAI specialist crew and final Supervisor composition. All eight agent definitions have exactly one scoped CRUD tool; framework delegation tools are disabled. Only selected specialists execute. `tools.py` validates the same request contracts and server-side service permissions. Writes require both the request checkbox and an explicit current write intent. No arbitrary SQL, identity overrides, user writes, incident deletion, or file uploads are exposed. Completed creation receipts are canonical plain text. Automatic agent retries are disabled to avoid repeating writes after provider failures.

The browser sends at most 12 completed alternating text turns and 64,000 history characters, with each message at most 16,000 characters. History is untrusted context, never identity or authorization. Current-request attachments support images, WAV/MP3, PDF and UTF-8 text formats, up to four/5 MB each/10 MB total; video is rejected. Binary payloads are excluded from validation errors and traces. Uploaded KBs remain metadata-only to Chat; their original previews remain in Knowledge.

Cancellation prevents subsequent model/tool work; an already committed mutation is retained. Error/cancellation responses tell the user to check the section before retrying. No conversation tables or new migration are introduced.
