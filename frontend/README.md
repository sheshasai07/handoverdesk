# Frontend

React, Vite, and TypeScript. All users have seven sections: Incident creation, Incident retrieval, Incident assignment, Root cause analysis, Update incident, Tracker, and Knowledge. Admins additionally see Database access. Each section uses direct database-backed REST services. A separate Chat section uses the Supervisor and specialist agents.

```powershell
npm ci
npm run dev
npm run build
```

Use Node.js 22+. Start the backend first. Vite proxies `/api` to `http://127.0.0.1:8000`, configurable with `DEV_API_TARGET`. For a separately hosted build set `VITE_API_BASE_URL` and configure backend `FRONTEND_ORIGINS`. Never put secrets in Vite variables.

Sign in manually or use the PoC Demo admin / Demo user buttons. Sessions remain in `sessionStorage` for the tab and are removed on logout/expiry. A fresh login opens Chat.

The creation page has a form and the actor's own submission history on the left, with complete saved details on the right. A successful submission resets the form and its UUID so a subsequent incident is new; failed retries retain the submission UUID. Retrieval searches the entire incident catalog using short-description text, date range, department, status, or exact incident number, and shows details/activity. Assignment, RCA and Updates each expose only that module's action form. Existing ownership, version, and lifecycle rules still apply.

Tracker displays shared totals, history, and person activity. Knowledge supports catalog search, a specific DOC-ID/title lookup, and adding documentation. Database access remains admin-only and read-only, with pagination and credential columns excluded.

Sections use regular authenticated JSON requests. Chat uses authenticated SSE, displays public agent/tool activity on the right, and streams the final answer. It keeps completed text history in this browser tab only, with logout/expiry/new-login reset and a New conversation control. Images, WAV/MP3 audio, PDF and UTF-8 text attachments are sent only with the current request and are not persisted. Video is not accepted. Allow requested changes authorizes explicit chat writes; service ownership rules remain enforced. Chat remains mounted when switching sections, and stops on sign-out. Responsive layouts place the result below the form on smaller screens.

Assignment shows the saved resolution assignee and people working on the incident, separately from Reported by. Unassigned incidents start with an empty assignee/team selection; there is no signed-in-user or creator default. The initial list includes assigned incidents too. After submission, the section displays the saved resolution assignment. Subsequent owner changes and incident-detail edits use Update incident, preserving the original submitter.

The pages now prioritize browsing: incident lists and knowledge records load on mount, show loading feedback, and put optional search/filters behind a disclosure control. Reset returns to the full list, while pagination uses the last applied filters rather than unfinished text in the form. RCA no longer starts with an implicit Assigned-only filter. Creation retains its own-record scope and personal search/reset controls.

Admin Knowledge has an **Upload KB** form for KB name, uploaded document, departments, and written-by author. Submitted-by is the signed-in admin and date/time are recorded by the server. Supported uploads are PDF/DOCX and UTF-8 TXT/MD/CSV/JSON/LOG, up to 5 MB. The detail panel shows submission metadata and a preview sourced from the stored original document, plus an authenticated download button. The upload action is hidden for members and protected by backend authorization.

Uploaded entries never render a text-body copy. PDFs use the native browser viewer through an authenticated Blob URL. DOCX files render with local `docx-preview` formatting; no external viewer receives the file. Text formats open directly from the stored Blob. Preview URLs and rendered content are released when switching records or leaving the view. Written notes/RCAs still use their normal text display. Install updated frontend dependencies with `npm ci`.

Incident lists now use `IncidentSummary` payloads, requesting full records only after selection. Creation history still loads complete details when a row is clicked. Workflow details appear before audit history finishes; timeline requests use small event summaries and stale requests cannot replace a newer incident's events. The admin monitor collapses large cells into expandable values to avoid laying out full audit JSON on every row. API JSON compression, connection reuse, and batched backend queries reduce network work.

Incident selection now highlights the clicked row immediately and shows a detail loading state. Failed/20-second timed-out reads expose a local retry control. Switching incidents aborts older detail/audit requests; narrow screens scroll to the detail pane. The JSON client coalesces identical simultaneous GETs (including development StrictMode requests) without retaining a record cache. Writes clear the in-flight lookup so later reads start fresh.
