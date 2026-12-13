"""Every service test uses a fresh in-memory SQLite database, never Turso."""

import os
import sqlite3

import pytest

# connection.py loads .env at import time. Empty shell values take precedence.
os.environ["TURSO_DATABASE_URL"] = ""
os.environ["TURSO_AUTH_TOKEN"] = ""

from app.db.connection import initialize_schema  # noqa: E402


@pytest.fixture(autouse=True)
def no_remote_database(monkeypatch):
    monkeypatch.setenv("TURSO_DATABASE_URL", "")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")


@pytest.fixture
def db():
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        initialize_schema(connection)
        for user_id, role in (("alice", "member"), ("bob", "member"),
                              ("carol", "member"), ("admin", "admin")):
            connection.execute(
                "INSERT INTO users(id,display_name,email,role,created_at) VALUES(?,?,?,?,?)",
                (user_id, user_id.title(), f"{user_id}@example.test", role,
                 "2026-01-01T00:00:00.000Z"),
            )
        connection.commit()
        yield connection
    finally:
        connection.close()
