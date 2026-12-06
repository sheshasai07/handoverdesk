# Backend database layer

From `backend/`, run the test suite with:

```powershell
python -m unittest discover -s tests -v
```

Tests force `DATABASE_PATH=:memory:` and clear Turso settings before connecting. They never use a database file or remote database.

Initialize the configured database with:

```powershell
python -m app.db.init_db
```

Without Turso settings, this creates `./data/handoverdesk.db`. Set `DATABASE_PATH` to another local path if needed. To use a **libSQL-backed** Turso database, install the optional driver with `python -m pip install -e ".[turso]"`, then set both `TURSO_DATABASE_URL` and `TURSO_AUTH_TOKEN`. Setting only one fails before connecting. The migrations run in filename order and record applied versions in `schema_migrations`. Production rollout requires checking FTS5 support on the actual provisioned Turso database.

The service functions are in `app.services.incidents`, `app.services.tracker`, and `app.services.knowledge`. They accept a DB-API connection and a trusted actor ID from a future server-side identity adapter; they do not accept actor identity from incident or document content. Callers should translate `ValueError`, `PermissionError`, `NotFound`, and `Conflict` into API errors when an HTTP layer is added. Stored status values are `open`, `in_progress`, and `completed`; an unassigned owner is `NULL`.

For the hierarchical CrewAI runner, install `python -m pip install -e ".[agents]"`, configure `CREWAI_MODEL` and the chosen provider's credentials, and call `app.agents.run_prompt(prompt, connection=connection, actor_id=trusted_actor_id)`. The default runner is read-only. Set `allow_mutations=True` only after the caller has established that the user explicitly requested a write. The runner returns `answer`, `actions`, `references`, and `needs_input`; action and reference IDs come from service tool results. The supervisor uses a zero-temperature LLM and delegates to seven workers with separate tool lists.
