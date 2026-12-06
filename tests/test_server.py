import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient
from langgraph.store.memory import InMemoryStore

from agent.graph import build_graph
from agent.logging_agent import LoggingAgent
from agent.plan_store import PlanStore
from server import app
from tests.test_plan_store import generated_plan


class ServerTest(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("agent.session._store", InMemoryStore()))
        logs = LoggingAgent(directory / "events.sqlite3")
        self.enterContext(patch("agent.session._logging_agent", logs))
        self.enterContext(patch("server.logs", logs))
        self.enterContext(patch("server.plans", PlanStore(directory / "plans.sqlite3")))
        self.client = self.enterContext(TestClient(app))

    def test_chat_plan_and_log_routes(self):
        plan = generated_plan()
        conditions = {"purpose": None, "style": None, "exclusions": [], **plan["conditions"]}
        with (
            patch("agent.graph.analyze_node", new=lambda _: {"conditions": conditions}),
            patch("agent.graph.plan_node", new=lambda _: {"tool_plan": []}),
            patch("agent.graph.execute_node", new=lambda _: {"tool_results": plan["tool_results"]}),
        ):
            graph = build_graph()
        with patch("agent.session.app", graph):
            first = self.client.post("/api/chat", json={"message": "코디 추천"})
            self.assertEqual(first.status_code, 200, first.text)
            session = first.json()["session_id"]
            second = self.client.post("/api/chat", json={"session_id": session, "message": "같은 조건"})

        self.assertEqual(second.status_code, 200, second.text)
        chat = second.json()
        self.assertEqual(chat["session_id"], session)
        self.assertTrue(chat["can_save"])
        self.assertEqual(set(chat), {"session_id", "run_id", "answer", "conditions", "can_save", "replan_count"})
        self.assertEqual(self.client.post("/api/plans", json={
            "session_id": session, "run_id": first.json()["run_id"],
        }).status_code, 404)

        save = {"session_id": session, "run_id": chat["run_id"], "end_time": "16:00"}
        created = self.client.post("/api/plans", json=save)
        self.assertEqual(created.status_code, 201, created.text)
        plan_id = created.json()["plan"]["id"]
        same_time = self.client.post("/api/plans", json=save)
        self.assertEqual(same_time.status_code, 201, same_time.text)
        self.assertEqual(same_time.json()["overlaps"][0]["id"], plan_id)
        path = f"/api/plans/{plan_id}"
        self.assertEqual(self.client.get(path).json(), created.json()["plan"])
        changed = self.client.patch(path, json={"place": "강남", "end_time": None})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertIsNone(changed.json()["plan"]["end_time"])
        self.assertEqual(changed.json()["plan"]["place"], "강남")
        self.assertEqual(self.client.patch(path, json={"date": None}).status_code, 422)
        self.assertEqual(len(self.client.get("/api/plans").json()), 2)
        self.assertEqual(self.client.delete(path).status_code, 204)
        self.assertEqual(self.client.get(path).status_code, 404)

        logs = self.client.get("/api/logs").json()
        self.assertEqual(logs[0]["run_count"], 2)
        log_path = f"/api/logs/{session}"
        detail = self.client.get(log_path).json()
        self.assertEqual(detail["events"][0]["type"], "stage.started")
        self.assertEqual(detail["events"][-1]["run_id"], chat["run_id"])
        run_events = self.client.get(log_path, params={"run_id": chat["run_id"]}).json()["events"]
        self.assertEqual(len(run_events), 10)
        self.assertEqual({event["run_id"] for event in run_events}, {chat["run_id"]})
        self.assertEqual(self.client.get(log_path, params={"run_id": "0" * 32}).status_code, 404)
        self.assertEqual(self.client.delete(log_path).json()["deleted_count"], 20)
        self.assertEqual(self.client.get(log_path).status_code, 404)

    def test_public_errors_and_openapi(self):
        with patch.dict(os.environ, {"GMS_KEY": ""}):
            response = self.client.post("/api/chat", json={"message": "코디 추천"})
        self.assertEqual(response.status_code, 503)
        self.assertIn("GMS_KEY", response.json()["detail"])
        response = self.client.post("/api/chat", json={"message": " ", "secret": "hidden-input"})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("hidden-input", response.text)
        openapi = self.client.get("/openapi.json").json()
        for path in ("/api/chat", "/api/plans", "/api/logs"):
            self.assertIn(path, openapi["paths"])
        self.assertEqual(self.client.get("/docs").status_code, 200)

    def test_frontend_and_assets_are_served_from_same_origin(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        for element in ("chat-form", "save-form", "plan-list", "edit-form", "delete-plan", "execution-list"):
            self.assertIn(f'id="{element}"', response.text)
        self.assertEqual(self.client.get("/assets/style.css").status_code, 200)
        self.assertEqual(self.client.get("/assets/app.js").status_code, 200)
        self.assertEqual(self.client.get("/favicon.ico").status_code, 204)
