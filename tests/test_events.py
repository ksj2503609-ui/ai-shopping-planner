from unittest import TestCase
from unittest.mock import Mock, patch

from langchain_core.runnables import RunnableLambda

from agent.events import call_tool, instrument_node, subscribe
from agent.graph import app
from agent.schemas import AnalyzedConditions, ProductSearchQueries, ToolPlan


class EventTest(TestCase):
    def test_graph_emits_ordered_events_and_runs_without_subscribers(self):
        outputs = {
            AnalyzedConditions: AnalyzedConditions(
                date=None, time=None, place=None, purpose=None, style=None,
                budget=100000, exclusions=[], reason="10만 원 예산을 명시",
            ),
            ToolPlan: ToolPlan(tool_names=["search_products", "get_product_details"], reason="상품 가격 비교"),
            ProductSearchQueries: ProductSearchQueries(
                top_query="셔츠", bottom_query="슬랙스", reason="상의와 하의가 필요",
            ),
        }
        llm = Mock()
        llm.with_structured_output.side_effect = lambda schema, **_: RunnableLambda(lambda _: outputs[schema])

        def search(query, **_):
            return {"ok": True, "data": {"products": [
                {"title": query, "product_id": "1" if query == "셔츠" else "2"},
            ]}}

        def detail(**_):
            return {"ok": True, "data": {
                "comparison_possible": True, "comparison_basis": "총액",
                "cheapest_store": {"total": 30000},
                "stores": [{"total": 30000}, {"total": 35000}],
            }}

        def broken_subscriber(event):
            event.clear()
            raise RuntimeError("subscriber failed")

        events = []
        unsubscribe_broken = subscribe(broken_subscriber)
        unsubscribe = subscribe(events.append)
        self.addCleanup(unsubscribe_broken)
        self.addCleanup(unsubscribe)
        state = {"user_input": "10만 원 코디", "session_id": "session-a"}
        with (
            patch("agent.nodes.get_llm", return_value=llm),
            patch("agent.product_search.search_products", side_effect=search),
            patch("agent.product_search.get_product_details", side_effect=detail),
        ):
            observed = app.invoke(state)
            unsubscribe()
            unsubscribe_broken()
            unobserved = app.invoke(state)

        self.assertEqual(observed["final_answer"], unobserved["final_answer"])
        self.assertNotEqual(observed["run_id"], unobserved["run_id"])
        self.assertEqual({event["run_id"] for event in events}, {observed["run_id"]})
        self.assertEqual({event["session_id"] for event in events}, {"session-a"})
        stages = ["analyze", "plan", "execute", "evaluate", "respond"]
        for event_type in ("stage.started", "stage.finished"):
            self.assertEqual([event["stage"] for event in events if event["type"] == event_type], stages)

        decisions = [event for event in events if event["type"] == "llm.decision"]
        self.assertEqual([event["reason"] for event in decisions], [
            "10만 원 예산을 명시", "상품 가격 비교", "상의와 하의가 필요",
        ])
        requests = [event for event in events if event["type"] == "tool.requested"]
        responses = [event for event in events if event["type"] == "tool.responded"]
        self.assertEqual([event["tool"] for event in requests], ["search_products"] * 2 + ["get_product_details"] * 2)
        self.assertEqual([event["call_id"] for event in requests], [event["call_id"] for event in responses])
        for request, response in zip(requests, responses):
            self.assertLess(events.index(request), events.index(response))
            self.assertGreaterEqual(response["duration_ms"], 0)
            self.assertTrue(response["ok"])
        self.assertEqual(requests[2]["inputs"], {"product_id": "1"})
        self.assertEqual(responses[2]["summary"]["stores_count"], 2)

    def test_failed_tool_emits_code_without_upstream_message(self):
        events = []
        self.addCleanup(subscribe(events.append))
        failed_tool = Mock(return_value={"ok": False, "error": {
            "code": "API_TIMEOUT", "message": "internal upstream details",
        }})

        def analyze(_):
            call_tool("search_products", failed_tool, query="셔츠")
            return {}

        instrument_node("analyze", analyze)({"session_id": "session-b"})
        response = next(event for event in events if event["type"] == "tool.responded")
        self.assertFalse(response["ok"])
        self.assertEqual(response["error_code"], "API_TIMEOUT")
        self.assertNotIn("internal upstream details", repr(events))
