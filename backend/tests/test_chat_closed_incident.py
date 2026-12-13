"""Chat RCA retries must identify an incident that is already completed."""

import pytest

from app.agents.tools import ToolContext, execute_table_crud
from app.services import incidents


def test_chat_reclose_reports_already_completed_without_second_write(db, monkeypatch):
    monkeypatch.setattr(incidents.secrets, "token_hex", lambda _: "82652a8e1ebe")
    created = incidents.create_incident(db, "alice", "Gateway outage", "Rollback required", ["BACKEND"])
    assert created["incident_number"] == "INC-82652A8E1EBE"
    assigned = incidents.claim_incident(db, created["incident_number"], "alice", "bob", ["bob", "carol"], created["version"])
    closed = incidents.close_incident(
        db, created["incident_number"], "bob", assigned["version"],
        "A deployment changed the gateway route.", [{"user_id": "carol"}],
    )
    before = {
        table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in ("incident_rcas", "rca_supporters", "knowledge_document_incidents", "incident_events")
    }
    context = ToolContext(db, "bob", allow_mutations=True)

    with pytest.raises(incidents.Conflict, match="already completed"):
        execute_table_crud(
            context, "RCA", "update", "incidents",
            data={
                "action": "close", "incident_number": "INC-82652A8E1EBE",
                "version": closed["version"], "narrative": "Close it again",
                "supporters": [{"user_id": "carol"}],
            },
        )

    assert context.actions == []
    assert incidents.get_incident(db, "alice", created["incident_number"])["version"] == closed["version"]
    assert before == {
        table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
        for table in before
    }
