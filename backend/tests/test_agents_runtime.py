"""CrewAI construction smoke test; no model request or external database."""

import importlib.util
import os
import unittest
from unittest.mock import patch

from app.db.connection import connect, initialize_schema


@unittest.skipUnless(importlib.util.find_spec("crewai"), "CrewAI extra is not installed")
class CrewAIRuntimeTests(unittest.TestCase):
    def test_real_crew_construction_and_tool_scope(self):
        from crewai import Process
        from app.agents import build_crew

        with patch.dict(os.environ, {
            "DATABASE_PATH": ":memory:",
            "TURSO_DATABASE_URL": "",
            "TURSO_AUTH_TOKEN": "",
            "OPENAI_API_KEY": "test-key-no-network-call",
            "CREWAI_TELEMETRY_OPT_OUT": "true",
        }):
            connection = connect()
            try:
                initialize_schema(connection)
                connection.execute("INSERT INTO users(id,display_name,email,role,created_at) VALUES(?,?,?,?,?)", ("alice", "Alice", "alice@example.test", "member", "2026-01-01T00:00:00.000Z"))
                connection.commit()
                crew, receipts = build_crew(connection, "alice", model="openai/gpt-4o-mini", allow_mutations=True)
                self.assertEqual(crew.process, Process.hierarchical)
                self.assertEqual(len(crew.agents), 7)
                self.assertEqual(crew.manager_agent.role, "Supervisor")
                self.assertEqual({tool.name for tool in crew.manager_agent.tools}, {"route_request", "request_missing_fields", "compose_response"})
                self.assertTrue(all(not agent.allow_delegation for agent in crew.agents))
                created = crew.agents[0].tools[0].run(headline="Outage", details="Service down", department_codes=["UI"])
                self.assertEqual(created["incident_number"], "INC-000001")
                self.assertEqual(receipts.actions[0]["tool"], "create_incident")
            finally:
                connection.close()
