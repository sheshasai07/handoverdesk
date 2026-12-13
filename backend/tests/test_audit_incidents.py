"""Incident audit behavior against the repository's :memory: SQLite fixture."""

from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "audit_incidents.py"
spec = spec_from_file_location("audit_incidents", SCRIPT)
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


def insert_incident(db, number, status, updated_at):
    owned = status in ("assigned", "completed")
    completed_at = updated_at if status == "completed" else None
    cursor = db.execute(
        "INSERT INTO incidents(incident_number,headline,details,status,created_by,owner_user_id,"
        "created_at,updated_at,assigned_at,completed_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (number, number, "Audit fixture", status, "alice", "bob" if owned else None,
         "2026-03-01T00:00:00.000Z", updated_at,
         "2026-03-02T00:00:00.000Z" if owned else None, completed_at),
    )
    return cursor.lastrowid


def test_audit_finds_only_inactive_open_and_completed_without_rca(db):
    stale = insert_incident(db, "INC-100001", "open", "2026-04-01T00:00:00.000Z")
    insert_incident(db, "INC-100002", "open", "2026-04-10T00:00:00.000Z")
    insert_incident(db, "INC-100003", "open", "2026-04-08T00:00:00.000Z")
    insert_incident(db, "INC-100004", "assigned", "2026-04-01T00:00:00.000Z")
    missing = insert_incident(db, "INC-100005", "completed", "2026-04-09T00:00:00.000Z")
    present = insert_incident(db, "INC-100006", "completed", "2026-04-09T00:00:00.000Z")
    db.execute(
        "INSERT INTO incident_rcas(incident_id,narrative,submitted_by,submitted_at) VALUES(?,?,?,?)",
        (present, "Root cause", "bob", "2026-04-09T00:00:00.000Z"),
    )
    db.commit()

    result = audit.audit_incidents(
        db, stale_days=7, as_of=datetime(2026, 4, 15, tzinfo=timezone.utc)
    )

    assert result == {
        "stale_open": [{"incident_number": "INC-100001", "updated_at": "2026-04-01T00:00:00.000Z"}],
        "completed_without_rca": [{"incident_number": "INC-100005", "completed_at": "2026-04-09T00:00:00.000Z"}],
    }
    assert stale != missing


def test_audit_rejects_invalid_staleness_window(db):
    for days in (0, -1):
        with pytest.raises(ValueError, match="positive"):
            audit.audit_incidents(db, stale_days=days)
