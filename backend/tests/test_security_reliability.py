"""Security and retry regressions using only the shared :memory: fixture."""

from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.services import incidents
from main import create_app, get_db


def test_login_validation_does_not_echo_rejected_password(db):
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db
    secret = "sensitive-password-" + "x" * 1024

    response = TestClient(app).post(
        "/api/v1/auth/login", json={"username": "alice", "password": secret}
    )

    assert response.status_code == 422
    assert secret not in response.text
    assert all("input" not in error for error in response.json()["details"]["errors"])


class HiddenFirstRetryLookup:
    """Reproduce another writer committing a request ID after our first read."""

    def __init__(self, connection):
        self.connection = connection
        self.hidden = False

    def execute(self, sql, parameters=()):
        if sql.startswith("SELECT id,created_by FROM incidents WHERE request_id=?") and not self.hidden:
            self.hidden = True
            return self.connection.execute("SELECT id,created_by FROM incidents WHERE 0")
        return self.connection.execute(sql, parameters)

    def __getattr__(self, name):
        return getattr(self.connection, name)


def test_concurrent_submission_retry_returns_existing_incident(db):
    request_id = str(uuid4())
    existing = incidents.create_incident(
        db, "alice", "First submission", "Existing details", ["BACKEND"], request_id=request_id
    )

    replay = incidents.create_incident(
        HiddenFirstRetryLookup(db), "alice", "Repeated submission", "Repeated details",
        ["BACKEND"], request_id=request_id,
    )

    assert replay == existing
    assert db.execute("SELECT count(*) FROM incidents").fetchone()[0] == 1


def test_concurrent_submission_retry_rejects_other_creator(db):
    request_id = str(uuid4())
    incidents.create_incident(
        db, "alice", "First submission", "Existing details", ["BACKEND"], request_id=request_id
    )

    with pytest.raises(incidents.Conflict, match="submission ID is already in use"):
        incidents.create_incident(
            HiddenFirstRetryLookup(db), "bob", "Repeated submission", "Repeated details",
            ["BACKEND"], request_id=request_id,
        )
