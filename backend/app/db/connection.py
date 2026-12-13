"""Remote Turso DB-API connections and ordered SQL migrations."""

import os
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv


MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"

# Shell settings, including empty test overrides, take precedence over .env.
load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)


def connect():
    url = os.getenv("TURSO_DATABASE_URL", "").strip()
    token = os.getenv("TURSO_AUTH_TOKEN", "").strip()
    if not url or not token:
        raise ValueError("TURSO_DATABASE_URL and TURSO_AUTH_TOKEN are required")
    target = urlsplit(url)
    if target.scheme != "libsql" or not target.hostname:
        raise ValueError("TURSO_DATABASE_URL must be a remote libsql:// database URL")

    import libsql

    connection = libsql.connect(database=url, auth_token=token)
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
    applied = {row[0] for row in connection.execute("SELECT name FROM schema_migrations").fetchall()}
    for migration in sorted(MIGRATIONS.glob("*.sql")):
        if migration.name in applied:
            continue
        sql = migration.read_text(encoding="utf-8")
        rebuild = sql.startswith("-- rebuild-with-child-record-backups")
        try:
            connection.execute("BEGIN")
            for statement in _statements(sql):
                connection.execute(statement)
            if rebuild and connection.execute("PRAGMA foreign_key_check").fetchall():
                raise ValueError("Migration would break existing foreign-key references")
            connection.execute("INSERT INTO schema_migrations(name) VALUES(?)", (migration.name,))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
