from unittest import TestCase
from unittest.mock import call, patch

from agent.graph import build_graph
from tests.test_execute import make_state


class ReplanTest(TestCase):
    def run_scenario(self, top_price=None, blocked=False):
        state = make_state()
        plan = state["tool_plan"]

        def search(query, **kwargs):
            if blocked:
                return {"ok": False, "error": {"code": "RATE_LIMIT"}}
            item = {
                "셔츠": {"title": "셔츠", "product_id": "101"},
                "긴팔 셔츠": {"title": "긴팔 셔츠", "product_id": "102"},
                "슬랙스": {"title": "슬랙스", "product_id": "201"},
            }[query]
            return {"ok": True, "data": {"products": [item]}}

        def detail(product_id):
            total = {"101": 70000, "102": top_price, "201": 40000}[product_id]
            if total is None:
                return {"ok": False, "error": {"code": "NO_PRODUCT_DETAIL"}}
            return {"ok": True, "data": {
                "comparison_possible": True,
                "comparison_basis": "총액",
                "cheapest_store": {"total": total},
            }}

        def queries(llm, conditions, weather):
            return {"top": "긴팔 셔츠" if "재계획" in conditions else "셔츠", "bottom": "슬랙스"}

        with (
            patch("agent.graph.analyze_node", new=lambda _: {"conditions": state["conditions"]}),
            patch("agent.graph.plan_node", new=lambda _: {"tool_plan": plan}),
            patch("agent.nodes.get_llm"),
            patch("agent.nodes.search_places", return_value={"ok": True, "data": {"places": [
                {"latitude": 37.544, "longitude": 127.056},
            ]}}) as places,
            patch("agent.nodes.get_weather", return_value={"ok": True, "data": {"temperature_c": 12}}) as weather,
            patch("agent.product_search.generate_search_queries", side_effect=queries),
            patch("agent.product_search.search_products", side_effect=search) as searches,
            patch("agent.product_search.get_product_details", side_effect=detail) as details,
        ):
            result = build_graph().invoke({"user_input": state["user_input"]})

        places.assert_called_once()
        weather.assert_called_once()
        if blocked:
            searches.assert_called_once()
            details.assert_not_called()
        else:
            self.assertEqual(
                [request.kwargs["query"] for request in searches.call_args_list],
                ["셔츠", "슬랙스", "긴팔 셔츠"],
            )
            self.assertEqual(details.call_args_list, [
                call(product_id="101"), call(product_id="201"), call(product_id="102"),
            ])
        return result

    def test_over_budget_replaces_only_top(self):
        result = self.run_scenario(top_price=50000)
        self.assertEqual(result["replan_count"], 1)
        self.assertEqual(result["evaluation"]["checks"]["budget"]["confirmed_total"], 90000)
        self.assertEqual(result["replan"], {})

    def test_stops_after_three_replans_without_duplicate_calls(self):
        result = self.run_scenario()
        self.assertEqual(result["replan_count"], 3)
        self.assertEqual(result["execution_history"].count("replan"), 3)
        self.assertIn("재계획 3회", result["final_answer"])

    def test_rate_limit_stops_before_replanning(self):
        result = self.run_scenario(blocked=True)
        self.assertNotIn("replan", result["execution_history"])
        self.assertIn("RATE_LIMIT", result["final_answer"])
