"""DB-API connection selection and ordered, engine-neutral SQL migrations."""

import os
import sqlite3
from pathlib import Path


MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"


def connect():
    url = os.getenv("TURSO_DATABASE_URL", "").strip()
    token = os.getenv("TURSO_AUTH_TOKEN", "").strip()
    if bool(url) != bool(token):
        raise ValueError("TURSO_DATABASE_URL and TURSO_AUTH_TOKEN must be set together")
    if url:
        import libsql

        connection = libsql.connect(database=url, auth_token=token)
    else:
        path = os.getenv("DATABASE_PATH", "./data/handoverdesk.db")
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # A request-scoped connection may cross FastAPI's dependency/endpoint threads.
        connection = sqlite3.connect(path, check_same_thread=False)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _statements(sql):
    statement = ""
    for line in sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            if statement.strip():
                yield statement
            statement = ""
    if statement.strip():
        raise ValueError("Incomplete SQL migration")


def initialize_schema(connection):
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY)")
    connection.commit()
    applied = {row[0] for row in connection.execute("SELECT name FROM schema_migrations")}
    for migration in sorted(MIGRATIONS.glob("*.sql")):
        if migration.name in applied:
            continue
        try:
            connection.execute("BEGIN")
            for statement in _statements(migration.read_text(encoding="utf-8")):
                connection.execute(statement)
            connection.execute("INSERT INTO schema_migrations(name) VALUES(?)", (migration.name,))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
