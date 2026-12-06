"""HTTP contract tests; every connection is an in-memory SQLite database."""

import os
import sqlite3
import unittest
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient

from app.db.connection import initialize_schema
from main import create_app, get_db


class APITests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "DATABASE_PATH": ":memory:",
            "TURSO_DATABASE_URL": "",
            "TURSO_AUTH_TOKEN": "",
            "APP_ENV": "development",
            "DEV_ACTOR_ID": "alice",
            "AUTH_JWT_SECRET": "test-only-signing-secret-32-bytes-long",
            "FRONTEND_ORIGINS": "https://handoverdesk.example",
            "CREWAI_MODEL": "test/model",
        })
        self.env.start()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.execute("PRAGMA foreign_keys=ON")
        initialize_schema(self.db)
        for user_id, role in (("alice", "member"), ("bob", "member"), ("admin", "admin")):
            self.db.execute("INSERT INTO users(id,display_name,email,role,created_at) VALUES(?,?,?,?,?)", (user_id, user_id, f"{user_id}@example.test", role, "2026-01-01T00:00:00.000Z"))
        self.db.commit()
        self.app = create_app()
        self.app.dependency_overrides[get_db] = lambda: self.db
        self.client_context = TestClient(self.app)
        self.client = self.client_context.__enter__()

    def tearDown(self):
        self.client_context.__exit__(None, None, None)
        self.db.close()
        self.env.stop()

    def test_health_cors_and_untrusted_identity(self):
        self.assertEqual(self.client.get("/health").json()["status"], "ok")
        preflight = self.client.options("/api/v1/incidents", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
        self.assertEqual(preflight.headers["access-control-allow-origin"], "http://localhost:5173")
        production = self.client.options("/api/v1/incidents", headers={"Origin": "https://handoverdesk.example", "Access-Control-Request-Method": "POST"})
        self.assertEqual(production.headers["access-control-allow-origin"], "https://handoverdesk.example")
        rejected = self.client.options("/api/v1/incidents", headers={"Origin": "https://other.example", "Access-Control-Request-Method": "POST"})
        self.assertNotIn("access-control-allow-origin", rejected.headers)
        with patch.dict(os.environ, {"APP_ENV": "production"}):
            production_app = create_app()
            production_app.dependency_overrides[get_db] = lambda: self.db
            with TestClient(production_app) as production_client:
                local = production_client.options("/api/v1/incidents", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST"})
                self.assertNotIn("access-control-allow-origin", local.headers)
        with patch.dict(os.environ, {"APP_ENV": "production", "DEV_ACTOR_ID": ""}):
            response = self.client.get("/api/v1/incidents", headers={"X-Actor-Id": "admin"})
            self.assertEqual(response.status_code, 401)
            token = jwt.encode({"sub": "alice", "exp": 4102444800}, "test-only-signing-secret-32-bytes-long", algorithm="HS256")
            self.assertEqual(self.client.get("/api/v1/incidents", headers={"Authorization": f"Bearer {token}"}).status_code, 200)

    def test_incident_lifecycle_and_error_mapping(self):
        bad = self.client.post("/api/v1/incidents", json={"headline": "Outage", "details": "Service down", "department_codes": ["UI"], "created_by": "admin"})
        self.assertEqual(bad.status_code, 422)
        created = self.client.post("/api/v1/incidents", json={"headline": "Outage", "details": "Service down", "department_codes": ["UI", "BACKEND"]})
        self.assertEqual(created.status_code, 201)
        item = created.json()
        number = item["incident_number"]
        self.assertEqual((item["status"], item["owner_user_id"], item["created_by"]), ("open", None, "alice"))
        self.assertEqual(self.client.get(f"/api/v1/incidents/{number}").json()["incident_number"], number)
        self.assertEqual(len(self.client.get("/api/v1/incidents", params={"department_code": "BACKEND"}).json()["items"]), 1)
        claim = self.client.post(f"/api/v1/incidents/{number}/claim", json={"owner_user_id": "alice", "team_user_ids": ["alice", "bob"], "version": 1})
        self.assertEqual(claim.status_code, 200)
        self.assertEqual(claim.json()["status"], "in_progress")
        self.assertEqual(self.client.post(f"/api/v1/incidents/{number}/claim", json={"owner_user_id": "alice", "team_user_ids": ["alice"], "version": 1}).status_code, 409)
        self.assertEqual(self.client.patch(f"/api/v1/incidents/{number}", json={"version": 2, "headline": "Corrected"}).status_code, 422)
        updated = self.client.patch(f"/api/v1/incidents/{number}", json={"version": 2, "reason": "Correct title", "headline": "Corrected"})
        self.assertEqual(updated.json()["version"], 3)
        invalid_supporter = self.client.post(f"/api/v1/incidents/{number}/close", json={"version": 3, "narrative": "Deployment caused the outage", "supporters": [{"user_id": "", "external_name": "Vendor"}]})
        self.assertEqual(invalid_supporter.status_code, 422)
        closed = self.client.post(f"/api/v1/incidents/{number}/close", json={"version": 3, "narrative": "Deployment caused the outage", "supporters": [{"user_id": "bob"}]})
        self.assertEqual(closed.json()["status"], "completed")
        self.assertEqual([event["event_type"] for event in self.client.get(f"/api/v1/incidents/{number}/events").json()], ["created", "assigned", "updated", "closed"])

    def test_tracker_knowledge_and_chat(self):
        self.assertEqual(self.client.get("/api/v1/analytics/summary", params={"from": "2020-01-01T00:00:00.000Z", "to": "2100-01-01T00:00:00.000Z"}).status_code, 403)
        with patch.dict(os.environ, {"DEV_ACTOR_ID": "admin"}):
            saved = self.client.post("/api/v1/knowledge", json={"kind": "technical_doc", "module": "UI", "title": "Recovery", "body": "Restore frontend service", "department_codes": ["UI"]})
            self.assertEqual(saved.status_code, 201)
            summary = self.client.get("/api/v1/analytics/summary", params={"from": "2020-01-01T00:00:00.000Z", "to": "2100-01-01T00:00:00.000Z"})
            self.assertEqual(summary.status_code, 200)
            series = self.client.get("/api/v1/analytics/timeseries", params={"from": "2020-01-01T00:00:00.000Z", "to": "2100-01-01T00:00:00.000Z", "bucket": "month"})
            self.assertEqual(series.status_code, 200)
        self.assertEqual(self.client.get("/api/v1/knowledge", params={"query": "frontend"}).json()["items"][0]["id"], saved.json()["id"])
        self.assertEqual(self.client.get(f"/api/v1/knowledge/{saved.json()['id']}").json()["title"], "Recovery")
        self.assertEqual(self.client.get("/api/v1/analytics/people/alice").status_code, 200)
        with patch("main.run_prompt", return_value={"answer": "Found", "actions": [], "references": [], "needs_input": []}) as runner:
            response = self.client.post("/api/chat", json={"message": "Find the recovery guide"})
            self.assertEqual(response.json()["answer"], "Found")
            self.assertFalse(runner.call_args.kwargs["allow_mutations"])
            self.client.post("/api/chat", json={"message": "Save this guide", "allow_mutations": True})
            self.assertTrue(runner.call_args.kwargs["allow_mutations"])
            self.assertEqual(runner.call_args.kwargs["actor_id"], "alice")
            with patch.dict(os.environ, {"CREWAI_MODEL": ""}):
                self.assertEqual(self.client.post("/api/chat", json={"message": "Find the guide"}).status_code, 503)


if __name__ == "__main__":
    unittest.main()
