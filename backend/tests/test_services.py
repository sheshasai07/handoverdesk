import os
import sqlite3
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app.db.connection import connect, initialize_schema
from app.services import incidents, knowledge, tracker


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"DATABASE_PATH": ":memory:", "TURSO_DATABASE_URL": "", "TURSO_AUTH_TOKEN": ""})
        self.env.start()
        self.db = connect()
        initialize_schema(self.db)
        for user_id, role in (("alice", "member"), ("bob", "member"), ("admin", "admin")):
            self.db.execute("INSERT INTO users(id,display_name,email,role,created_at) VALUES(?,?,?,?,?)", (user_id, user_id, f"{user_id}@example.test", role, "2026-01-01T00:00:00.000Z"))
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.env.stop()

    def test_connection_configuration(self):
        self.assertIsInstance(self.db, sqlite3.Connection)
        with ThreadPoolExecutor(max_workers=1) as pool:
            self.assertEqual(pool.submit(lambda: self.db.execute("SELECT 1").fetchone()[0]).result(), 1)
        initialize_schema(self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM schema_migrations").fetchone()[0], 2)
        with patch.dict(os.environ, {"TURSO_DATABASE_URL": "libsql://example", "TURSO_AUTH_TOKEN": ""}):
            with self.assertRaises(ValueError):
                connect()
        fake_connection = sqlite3.connect(":memory:")
        fake_connect = Mock(return_value=fake_connection)
        fake = SimpleNamespace(connect=fake_connect)
        with patch.dict(os.environ, {"TURSO_DATABASE_URL": "libsql://example", "TURSO_AUTH_TOKEN": "secret"}), patch.dict(sys.modules, {"libsql": fake}):
            self.assertIs(connect(), fake_connection)
        fake_connect.assert_called_once_with(database="libsql://example", auth_token="secret")
        self.assertEqual(fake_connection.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        fake_connection.close()

    def test_lifecycle_audit_and_conflict(self):
        item = incidents.create_incident(self.db, "alice", "Failure", "Service unavailable", ["UI", "BACKEND"])
        self.assertEqual((item["status"], item["owner_user_id"], item["incident_number"]), ("open", None, "INC-000001"))
        self.assertEqual(len(incidents.search_incidents(self.db, "alice", department_code="BACKEND")["items"]), 1)
        claimed = incidents.claim_incident(self.db, item["incident_number"], "alice", "alice", ["alice", "bob"], item["version"])
        self.assertEqual((claimed["status"], claimed["version"]), ("in_progress", 2))
        with self.assertRaises(incidents.Conflict):
            incidents.claim_incident(self.db, item["incident_number"], "bob", "bob", ["bob"], 1)
        with self.assertRaises(ValueError):
            incidents.update_incident(self.db, item["incident_number"], "alice", 2, reason="", headline="Changed")
        with self.assertRaises(ValueError):
            incidents.get_incident(self.db, "alice", "INC-0000001")
        updated = incidents.update_incident(self.db, item["incident_number"], "alice", 2, reason="Corrected title", headline="Changed")
        self.assertEqual(updated["version"], 3)
        self.assertEqual(self.db.execute("SELECT count(*) FROM incident_updates_log").fetchone()[0], 1)
        closed = incidents.close_incident(self.db, item["incident_number"], "alice", 3, "A deploy caused the outage.", [{"user_id": "bob"}, {"external_name": "Vendor", "organization": "ACME"}])
        self.assertEqual(closed["status"], "completed")
        self.assertEqual(len(closed["supporters"]), 2)
        self.assertEqual([e["event_type"] for e in incidents.get_incident_events(self.db, "alice", item["incident_number"])], ["created", "assigned", "updated", "closed"])

    def test_analytics_and_knowledge(self):
        item = incidents.create_incident(self.db, "alice", "Failure", "Service unavailable", ["UI"])
        claimed = incidents.claim_incident(self.db, item["incident_number"], "alice", "alice", ["alice", "bob"], 1)
        incidents.close_incident(self.db, item["incident_number"], "alice", 2, "Root cause and fix", [{"user_id": "bob"}])
        with self.assertRaises(PermissionError):
            tracker.incident_summary(self.db, "alice", "2020-01-01T00:00:00.000Z", "2100-01-01T00:00:00.000Z")
        summary = tracker.incident_summary(self.db, "admin", "2020-01-01T00:00:00.000Z", "2100-01-01T00:00:00.000Z")
        self.assertEqual((summary["created"], summary["completed"]), (1, 1))
        self.assertEqual(tracker.person_activity(self.db, "bob", "bob", "2020-01-01T00:00:00.000Z", "2100-01-01T00:00:00.000Z")["helped"], 1)
        self.db.execute("UPDATE incident_team SET added_at=? WHERE user_id=?", ("2019-01-01T00:00:00.000Z", "bob"))
        self.db.commit()
        self.assertEqual(tracker.person_activity(self.db, "bob", "bob", "2020-01-01T00:00:00.000Z", "2100-01-01T00:00:00.000Z")["helped"], 0)
        doc = knowledge.save_knowledge_document(self.db, "admin", kind="technical_doc", module="UI", title="React recovery", body="Restore the frontend", department_codes=["UI"])
        self.assertEqual(knowledge.search_knowledge(self.db, "alice", query="frontend")["items"][0]["id"], doc["id"])
        self.assertEqual(knowledge.search_knowledge(self.db, "alice", query="frontend", department_code="BACKEND")["items"], [])

    def test_pagination_transfer_and_fts_updates(self):
        first = incidents.create_incident(self.db, "alice", "First", "One", ["UI"])
        second = incidents.create_incident(self.db, "alice", "Second", "Two", ["UI"])
        page = incidents.search_incidents(self.db, "alice", limit=1)
        self.assertEqual(page["items"][0]["incident_number"], second["incident_number"])
        with self.assertRaises(ValueError):
            incidents.search_incidents(self.db, "alice", created_from="bad-date")
        self.assertEqual(incidents.search_incidents(self.db, "alice", limit=1, cursor=page["next_cursor"])["items"][0]["incident_number"], first["incident_number"])
        incidents.claim_incident(self.db, first["incident_number"], "alice", "alice", ["alice", "bob"], 1)
        with self.assertRaises(PermissionError):
            incidents.update_incident(self.db, first["incident_number"], "bob", 2, reason="Transfer", owner_user_id="bob")
        transferred = incidents.update_incident(self.db, first["incident_number"], "alice", 2, reason="New lead", owner_user_id="bob")
        self.assertEqual(transferred["owner_user_id"], "bob")
        self.assertEqual(incidents.get_incident_events(self.db, "alice", first["incident_number"])[-1]["event_type"], "transferred")
        self.db.execute("UPDATE incident_team SET added_at=? WHERE incident_id=? AND user_id=?", ("2020-01-01T00:00:00.000Z", first["id"], "bob"))
        self.db.commit()
        incidents.update_incident(self.db, first["incident_number"], "bob", 3, reason="Team review", team_user_ids=["alice", "bob"])
        self.assertEqual(self.db.execute("SELECT added_at FROM incident_team WHERE incident_id=? AND user_id=?", (first["id"], "bob")).fetchone()[0], "2020-01-01T00:00:00.000Z")
        with self.assertRaises(PermissionError):
            knowledge.save_knowledge_document(self.db, "alice", kind="technical_doc", module="UI", title="No", body="No", department_codes=["UI"])
        a = knowledge.save_knowledge_document(self.db, "admin", kind="technical_doc", module="UI", title="Frontend guide", body="Frontend work", department_codes=["UI"])
        b = knowledge.save_knowledge_document(self.db, "admin", kind="technical_doc", module="UI", title="Frontend recovery", body="Frontend repair", department_codes=["UI"])
        fts_page = knowledge.search_knowledge(self.db, "alice", query="frontend", limit=1)
        self.assertEqual(len(fts_page["items"]), 1)
        self.assertIsNotNone(fts_page["next_cursor"])
        self.assertEqual(len(knowledge.search_knowledge(self.db, "alice", query="frontend", limit=1, cursor=fts_page["next_cursor"])["items"]), 1)
        knowledge.update_knowledge_document(self.db, a["id"], "admin", body="Revised content")
        self.assertEqual([x["id"] for x in knowledge.search_knowledge(self.db, "alice", query="revised")["items"]], [a["id"]])


if __name__ == "__main__":
    unittest.main()
