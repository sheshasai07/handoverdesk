# Repository instructions

## Current state and stack

HandOverDesk has a FastAPI backend and a React/Vite/TypeScript frontend. Direct incident, tracker, knowledge, and admin workflows call backend services through REST routes. Chat uses a CrewAI Supervisor and seven specialists with scoped tools; it requires OpenRouter configuration. The application connects to a remote Turso `libsql://` database with FTS5. It has no local database fallback. SQLite `:memory:` is reserved for isolated verification.

`docs/PLAN.md` and `docs/architecture.svg` are design references; check the current code and READMEs before treating a planned detail as implemented.

## Module map

- `backend/main.py`: FastAPI routes, authentication dependencies, middleware, and startup/shutdown.
- `backend/app/api/models.py`: typed HTTP request models.
- `backend/app/auth/`: password verification and login.
- `backend/app/agents/`: Supervisor, specialists, scoped tools, Chat streaming, and OpenRouter integration.
- `backend/app/services/`: incident, tracker, knowledge/document, and admin rules and database queries.
- `backend/app/db/`: Turso connection, connection pool, schema initialization, and explicit seed commands.
- `backend/migrations/`: ordered SQL migrations, including FTS5 and knowledge attachments.
- `backend/tests/`: isolated pytest service tests using fresh `:memory:` SQLite connections.
- `frontend/src/api/client.ts`: typed browser API client.
- `frontend/src/components/`: shared UI and login screen.
- `frontend/src/features/`: Chat, incident sections, tracker, knowledge, and admin UI.
- `frontend/src/App.tsx`, `main.tsx`, and `styles.css`: app shell, entry point, and styling.

There is currently no `frontend/tests/` directory, backend repository layer, or frontend pages directory.

## Run and build commands

From `backend/`, install Python 3.11+ dependencies with `python -m pip install -e ".[agents]"`. Configure `backend/.env` from `.env.example` with both `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` plus `AUTH_JWT_SECRET`; add `OPENROUTER_API_KEY` for Chat. The backend loads `.env`, and shell variables take precedence. `APP_ENV=development` enables local Vite origins.

- `python -m app.db.init_db`: apply pending migrations to the configured Turso database. API startup also applies them.
- `python -m app.db.seed_users`: explicitly create the PoC demo accounts in Turso; startup does not seed them.
- `uvicorn main:app --reload`: run the API from `backend/` on port 8000.
- `python -m pip install -e ".[test]"` then `python -m pytest tests`: run backend tests with isolated in-memory SQLite.

From `frontend/`, use Node.js 22+:

- `npm ci`: install locked dependencies.
- `npm run dev`: start Vite on port 5173; `/api` proxies to `http://127.0.0.1:8000` unless `DEV_API_TARGET` is set.
- `npm run build`: type-check and build `dist/`.
- `npm run preview`: preview the built frontend.

The frontend must use `VITE_API_BASE_URL` at build time when hosted separately from the API. There is currently no `npm test` script or frontend test suite. See the root, backend, and frontend READMEs for setup details.

## Strict rules

1. **All database tests and verification must use `sqlite3.connect(":memory:")`. Never run tests against a real `.db` file or a live Turso URL.** Test setup must explicitly override `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN` to empty values and inject the in-memory connection; do not let `connect()` select a configured remote database.
2. Write characterization or unit tests before modifying application logic. Keep any database fixtures and verification in memory.
3. Change only the module relevant to the current task.
4. Never commit secrets or tokens. Keep `.env` untracked and inspect staged changes before committing.
