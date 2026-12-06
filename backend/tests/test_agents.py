import os
import sqlite3
import sys
import unittest
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from app.db.connection import connect, initialize_schema


class FakeTool:
    def __init__(self, name, function):
        self.name = name
        self.function = function

    def run(self, **kwargs):
        return self.function(**kwargs)


class FakeAgent:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class FakeLLM:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class FakeTask:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


class FakeCrew:
    kickoff_hook = None

    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)

    def kickoff(self, *, inputs):
        if type(self).kickoff_hook:
            type(self).kickoff_hook(self, inputs)
        return SimpleNamespace(pydantic=SimpleNamespace(answer="Done", needs_input=[]), raw="Done")


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"DATABASE_PATH": ":memory:", "TURSO_DATABASE_URL": "", "TURSO_AUTH_TOKEN": ""})
        self.env.start()
        self.db = connect()
        initialize_schema(self.db)
        self.db.execute("INSERT INTO users(id,display_name,email,role,created_at) VALUES(?,?,?,?,?)", ("alice", "Alice", "alice@example.test", "member", "2026-01-01T00:00:00.000Z"))
        self.db.commit()
        crewai = ModuleType("crewai")
        crewai.Agent, crewai.LLM, crewai.Task, crewai.Crew = FakeAgent, FakeLLM, FakeTask, FakeCrew
        crewai.Process = SimpleNamespace(hierarchical="hierarchical")
        tools = ModuleType("crewai.tools")
        tools.tool = lambda name, **kwargs: lambda function: FakeTool(name, function)
        self.modules = patch.dict(sys.modules, {"crewai": crewai, "crewai.tools": tools})
        self.modules.start()
        FakeCrew.kickoff_hook = None

    def tearDown(self):
        FakeCrew.kickoff_hook = None
        self.modules.stop()
        self.db.close()
        self.env.stop()

    def test_hierarchy_and_strict_tool_scopes(self):
        from app.agents.crew import build_crew

        crew, _ = build_crew(self.db, "alice", model="test/model")
        self.assertEqual(crew.process, "hierarchical")
        self.assertEqual(len(crew.agents), 7)
        self.assertEqual(crew.manager_agent.role, "Supervisor")
        self.assertTrue(crew.manager_agent.allow_delegation)
        self.assertEqual(crew.manager_agent.llm.temperature, 0.0)
        self.assertEqual({tool.name for tool in crew.manager_agent.tools}, {"route_request", "request_missing_fields", "compose_response"})
        expected = {
            "Incident Creation": {"create_incident"},
            "Incident Retrieval": {"get_incident", "search_incidents"},
            "Incident Assignment": {"get_incident", "claim_incident"},
            "RCA": {"get_incident", "close_incident"},
            "Update Incident": {"get_incident", "update_incident"},
            "Tracker": {"incident_summary", "incident_timeseries", "person_activity"},
            "Knowledge": {"search_knowledge", "get_knowledge_document", "save_knowledge_document"},
        }
        self.assertEqual({agent.role: {tool.name for tool in agent.tools} for agent in crew.agents}, expected)
        self.assertTrue(all(agent.allow_delegation is False for agent in crew.agents))

    def test_runner_records_only_committed_actions(self):
        from app.agents.crew import run_prompt

        def kickoff(crew, inputs):
            self.assertEqual(inputs["user_prompt"], "Create this incident")
            tool = crew.agents[0].tools[0]
            tool.run(headline="Outage", details="Service down", department_codes=["UI"])

        FakeCrew.kickoff_hook = kickoff
        result = run_prompt("Create this incident", connection=self.db, actor_id="alice", model="test/model", allow_mutations=True)
        self.assertEqual(result["answer"], "Done")
        self.assertEqual(result["actions"][0]["incident_number"], "INC-000001")
        self.assertEqual(result["references"], [{"incident_number": "INC-000001"}])
        self.assertEqual(self.db.execute("SELECT count(*) FROM incidents").fetchone()[0], 1)

    def test_mutations_require_explicit_runner_authorization(self):
        from app.agents.crew import build_crew

        crew, _ = build_crew(self.db, "alice", model="test/model")
        with self.assertRaises(PermissionError):
            crew.agents[0].tools[0].run(headline="Outage", details="Service down", department_codes=["UI"])
        self.assertEqual(self.db.execute("SELECT count(*) FROM incidents").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
