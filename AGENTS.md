# Repository instructions

## Current state and stack

This repository currently contains planning documentation only: `docs/PLAN.md` and `docs/architecture.svg`. There is no application code, dependency manifest, migration file, or test suite yet.

The planned stack is FastAPI and an eight-agent hierarchical CrewAI crew in the backend; React, Vite, and TypeScript in the frontend; local SQLite with FTS5 for development; and a libSQL-backed Turso database for production. The design and exact proposed schema are in `docs/PLAN.md`.

## Planned module map

- `backend/app/api/`: HTTP routes and request/response models.
- `backend/app/auth/`: identity and authorization.
- `backend/app/agents/`: Supervisor and seven specialist agents with typed tools.
- `backend/app/services/`: incident, RCA, tracker, and knowledge rules.
- `backend/app/repositories/`: parameterized database access.
- `backend/app/db/` and `backend/migrations/`: connection selection and SQL migrations.
- `backend/tests/`: backend tests.
- `frontend/src/api/`, `components/`, `features/`, `pages/`: browser client and UI.

These directories are planned; they do not exist yet.

## Run and test commands

No app run or test command is available yet because the backend and frontend have not been scaffolded. Establish and document exact commands when their dependency manifests and entry points are added. Do not claim a command works before it exists.

## Strict rules

1. Tests must always run against `:memory:` SQLite. Never run tests against a real `.db` file or a live Turso URL. Test setup must override any database environment variables that could select a file or Turso.
2. Write characterization or unit tests before modifying application logic.
3. Change only the module relevant to the current task.
4. Never commit secrets or tokens. Keep `.env` untracked, and inspect staged changes before committing.
