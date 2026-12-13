"""Characterize direct incident, tracker, and FTS5 knowledge service contracts."""

import json
import re

import pytest

from app.services import incidents, knowledge, tracker


def create_at(db, monkeypatch, when, headline, department_codes, *, actor_id="alice"):
    monkeypatch.setattr(incidents, "now", lambda: when)
    return incidents.create_incident(
        db, actor_id, headline, f"Details for {headline}", department_codes
    )


def assign_at(db, monkeypatch, when, item, owner="bob", team=None):
    monkeypatch.setattr(incidents, "now", lambda: when)
    return incidents.claim_incident(
        db, item["incident_number"], "alice", owner, team or [owner], item["version"]
    )


def close_at(db, monkeypatch, when, item, owner="bob"):
    monkeypatch.setattr(incidents, "now", lambda: when)
    return incidents.close_incident(
        db, item["incident_number"], owner, item["version"],
        "A deployment caused the outage; rollback restored service.",
        [{"user_id": "carol", "contribution": "Validated rollback"},
         {"external_name": "Vendor SRE", "organization": "Vendor", "contribution": "Assisted triage"}],
    )


def test_multi_department_creation_starts_open_and_unassigned(db, monkeypatch):
    item = create_at(db, monkeypatch, "2026-02-03T10:00:00.000Z", "Gateway outage", ["UI", "BACKEND"])

    assert re.fullmatch(r"INC-[0-9A-F]{12}", item["incident_number"])
    assert item["department_codes"] == ["BACKEND", "UI"]
    assert item["status"] == "open"
    assert item["owner_user_id"] is None  # Assignment is pending, not a separate initial status.
    assert item["team_user_ids"] == []
    assert item["assigned_at"] is None
    assert item["created_by"] == "alice"
    assert item["priority"] == 2
    assert item["version"] == 1
    assert [event["event_type"] for event in incidents.get_incident_events(db, "alice", item["incident_number"])] == ["created"]


def test_single_and_bulk_retrieval_filters_and_pagination(db, monkeypatch):
    first = create_at(db, monkeypatch, "2026-01-10T10:00:00.000Z", "Gateway outage", ["UI", "BACKEND"])
    second = create_at(db, monkeypatch, "2026-02-10T10:00:00.000Z", "Test runner delay", ["TESTING"])
    third = create_at(db, monkeypatch, "2026-03-10T10:00:00.000Z", "Gateway latency", ["BACKEND"])
    assigned = assign_at(db, monkeypatch, "2026-02-11T10:00:00.000Z", second)

    assert incidents.get_incident(db, "carol", first["incident_number"])["details"] == "Details for Gateway outage"
    backend_open = incidents.search_incidents(db, "alice", status="open", department_code="BACKEND")
    assert {item["incident_number"] for item in backend_open["items"]} == {first["incident_number"], third["incident_number"]}
    feb_onward = incidents.search_incidents(
        db, "alice", query="gateway", created_from="2026-02-01T00:00:00.000Z",
        created_to="2026-04-01T00:00:00.000Z",
    )
    assert [item["incident_number"] for item in feb_onward["items"]] == [third["incident_number"]]
    owned = incidents.search_incidents(db, "alice", status="assigned", owner_user_id="bob")
    assert [item["incident_number"] for item in owned["items"]] == [assigned["incident_number"]]

    page1 = incidents.search_incidents(db, "alice", limit=1)
    page2 = incidents.search_incidents(db, "alice", limit=1, cursor=page1["next_cursor"])
    assert page1["next_cursor"] is not None
    assert page1["items"][0]["incident_number"] == third["incident_number"]
    assert page2["items"][0]["incident_number"] == second["incident_number"]


def test_assignment_moves_open_incident_to_assigned_with_owner_and_team(db, monkeypatch):
    created = create_at(db, monkeypatch, "2026-02-03T10:00:00.000Z", "Gateway outage", ["BACKEND"])
    item = assign_at(db, monkeypatch, "2026-02-03T11:00:00.000Z", created, team=["carol", "bob"])

    assert item["status"] == "assigned"  # Current schema's in-progress state.
    assert item["owner_user_id"] == "bob"
    assert item["team_user_ids"] == ["bob", "carol"]
    assert item["assigned_at"] == "2026-02-03T11:00:00.000Z"
    assert item["created_by"] == "alice"
    assert item["version"] == 2
    assert [event["event_type"] for event in incidents.get_incident_events(db, "alice", item["incident_number"])] == ["created", "assigned"]


def test_rca_closure_completes_incident_and_persists_supporters(db, monkeypatch):
    created = create_at(db, monkeypatch, "2026-02-03T10:00:00.000Z", "Gateway outage", ["BACKEND"])
    assigned = assign_at(db, monkeypatch, "2026-02-03T11:00:00.000Z", created, team=["bob", "carol"])
    closed = close_at(db, monkeypatch, "2026-02-04T09:00:00.000Z", assigned)

    assert closed["status"] == "completed"
    assert closed["completed_at"] == "2026-02-04T09:00:00.000Z"
    assert closed["rca"]["narrative"].startswith("A deployment caused")
    assert closed["supporters"] == [
        {"user_id": "carol", "external_name": None, "organization": None, "contribution": "Validated rollback"},
        {"user_id": None, "external_name": "Vendor SRE", "organization": "Vendor", "contribution": "Assisted triage"},
    ]
    linked = db.execute("SELECT count(*) FROM knowledge_document_incidents WHERE incident_id=?", (closed["id"],)).fetchone()[0]
    assert linked == 1
    assert incidents.get_incident(db, "alice", closed["incident_number"])["status"] == "completed"


def test_update_requires_reason_and_writes_before_after_audit(db, monkeypatch):
    created = create_at(db, monkeypatch, "2026-02-03T10:00:00.000Z", "Gateway outage", ["UI"])
    number = created["incident_number"]

    with pytest.raises(TypeError, match="reason"):
        incidents.update_incident(db, number, "alice", created["version"], headline="New title")
    for reason in ("", "   "):
        with pytest.raises(ValueError, match="reason is required"):
            incidents.update_incident(db, number, "alice", created["version"], reason=reason, headline="New title")
    assert db.execute("SELECT count(*) FROM incident_updates_log").fetchone()[0] == 0
    assert incidents.get_incident(db, "alice", number)["version"] == 1

    monkeypatch.setattr(incidents, "now", lambda: "2026-02-03T12:00:00.000Z")
    updated = incidents.update_incident(
        db, number, "alice", created["version"], reason="Correct the headline",
        headline="Gateway restored", department_codes=["UI", "BACKEND"],
    )
    assert updated["version"] == 2
    assert updated["headline"] == "Gateway restored"
    assert updated["department_codes"] == ["BACKEND", "UI"]
    log = db.execute("SELECT actor_user_id,reason,before_json,after_json FROM incident_updates_log").fetchone()
    assert log[:2] == ("alice", "Correct the headline")
    assert json.loads(log[2])["headline"] == "Gateway outage"
    assert json.loads(log[3])["headline"] == "Gateway restored"
    assert incidents.get_incident_events(db, "alice", number)[-1]["event_type"] == "updated"


def test_tracker_counts_and_default_six_month_person_history(db, monkeypatch):
    outside = create_at(db, monkeypatch, "2025-12-10T10:00:00.000Z", "Old outage", ["UI"])
    old_assigned = assign_at(db, monkeypatch, "2025-12-11T10:00:00.000Z", outside)
    close_at(db, monkeypatch, "2025-12-12T10:00:00.000Z", old_assigned)

    jan = create_at(db, monkeypatch, "2026-01-10T10:00:00.000Z", "January outage", ["UI"])
    jan_assigned = assign_at(db, monkeypatch, "2026-01-11T10:00:00.000Z", jan, team=["bob", "carol"])
    close_at(db, monkeypatch, "2026-01-12T10:00:00.000Z", jan_assigned)
    mar = create_at(db, monkeypatch, "2026-03-10T10:00:00.000Z", "March outage", ["TESTING"])
    assign_at(db, monkeypatch, "2026-03-11T10:00:00.000Z", mar, owner="carol", team=["bob", "carol"])
    jun = create_at(db, monkeypatch, "2026-06-10T10:00:00.000Z", "June outage", ["UI"])
    assign_at(db, monkeypatch, "2026-06-11T10:00:00.000Z", jun)

    start, end = "2026-01-01T00:00:00.000Z", "2026-07-01T00:00:00.000Z"
    summary = tracker.incident_summary(db, "alice", start, end)
    assert summary["created"] == 3
    assert summary["completed"] == 1
    assert summary["by_status"]["assigned"] == 2
    assert summary["by_status"]["completed"] == 1
    assert tracker.incident_summary(db, "alice", start, end, "UI")["created"] == 2
    assert tracker.incident_timeseries(db, "alice", start, end, "month") == [
        {"bucket": "2026-01", "created": 1, "completed": 1},
        {"bucket": "2026-03", "created": 1, "completed": 0},
        {"bucket": "2026-06", "created": 1, "completed": 0},
    ]
    history = tracker.person_activity(db, "alice", "bob", end=end)
    assert (history["from"], history["to"]) == (start, end)
    assert (history["assigned"], history["helped"], history["resolved"]) == (2, 3, 1)


def test_fts5_knowledge_search_and_update_triggers(db):
    saved = knowledge.save_knowledge_document(
        db, "alice", kind="technical_doc", module="Gateway", title="Recovery guide",
        body="Reset the quasar service before retrying.", department_codes=["BACKEND"],
    )
    knowledge.save_knowledge_document(
        db, "alice", kind="architecture", module="Gateway", title="Topology",
        body="The starship network uses three zones.", department_codes=["UI"],
    )
    result = knowledge.search_knowledge(db, "bob", query="quasar", kind="technical_doc", department_code="BACKEND")
    assert [item["id"] for item in result["items"]] == [saved["id"]]
    assert knowledge.search_knowledge(db, "bob", query="quasar", department_code="UI")["items"] == []

    knowledge.update_knowledge_document(db, saved["id"], "alice", body="Reset the nebula service before retrying.")
    assert knowledge.search_knowledge(db, "bob", query="quasar")["items"] == []
    assert [item["id"] for item in knowledge.search_knowledge(db, "bob", query="nebula")["items"]] == [saved["id"]]
