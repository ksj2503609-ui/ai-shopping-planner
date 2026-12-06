import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from langgraph.store.memory import InMemoryStore

from agent.events import subscribe
from agent.graph import build_graph
from agent.logging_agent import LoggingAgent
from agent.session import invoke_session


class LoggingAgentTest(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db_path = Path(directory) / "events.sqlite3"
        with (
            patch("agent.graph.analyze_node", new=lambda _: {"conditions": {}}),
            patch("agent.graph.plan_node", new=lambda _: {"tool_plan": []}),
        ):
            app = build_graph()
        self.enterContext(patch("agent.session.app", app))
        self.enterContext(patch("agent.session._store", InMemoryStore()))
        self.logger = LoggingAgent(self.db_path)
        self.enterContext(patch("agent.session._logging_agent", self.logger))

    def test_stores_original_events_in_session_and_execution_order(self):
        observed = []
        self.addCleanup(subscribe(observed.append))
        first = invoke_session("session-a", "첫 요청")
        second = invoke_session("session-b", "다른 세션")
        third = invoke_session("session-a", "후속 요청")

        for session, run_ids in (
            ("session-a", [first["run_id"], third["run_id"]]),
            ("session-b", [second["run_id"]]),
        ):
            events = self.logger.get_session_events(session)
            expected = [event for event in observed if event["session_id"] == session]
            self.assertEqual(events, expected)
            self.assertEqual(list(dict.fromkeys(event["run_id"] for event in events)), run_ids)
            self.assertEqual(len(events), 10 * len(run_ids))

        sessions = self.logger.list_sessions()
        self.assertEqual(
            [(item["session_id"], item["run_count"], item["event_count"]) for item in sessions],
            [("session-a", 2, 20), ("session-b", 1, 10)],
        )
        first_session_events = self.logger.get_session_events("session-a")
        self.assertEqual(sessions[0]["first_event_at"], first_session_events[0]["timestamp"])
        self.assertEqual(sessions[0]["last_event_at"], first_session_events[-1]["timestamp"])

    def test_delete_only_removes_requested_session(self):
        self.assertEqual(self.logger.list_sessions(), [])
        self.assertEqual(self.logger.get_session_events("missing"), [])
        self.assertEqual(self.logger.delete_session_events("missing"), 0)

        invoke_session("session-a", "첫 요청")
        invoke_session("session-b", "다른 세션")
        other_events = self.logger.get_session_events("session-b")
        self.assertEqual(self.logger.delete_session_events("session-a"), 10)

        reopened = LoggingAgent(self.db_path)
        self.assertEqual(reopened.get_session_events("session-a"), [])
        self.assertEqual(reopened.get_session_events("session-b"), other_events)
        self.assertEqual(reopened.delete_session_events("session-a"), 0)
        self.assertEqual([item["session_id"] for item in reopened.list_sessions()], ["session-b"])

    def test_sqlite_failure_does_not_interrupt_response(self):
        with (
            patch("agent.logging_agent.sqlite3.connect", side_effect=sqlite3.OperationalError("locked")) as connect,
            self.assertLogs("agent.logging_agent", level="WARNING"),
        ):
            result = invoke_session("session-a", "추천해줘")
        self.assertTrue(result["final_answer"])
        connect.assert_called_once()
