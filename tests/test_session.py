import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from langchain_core.runnables import RunnableLambda
from langgraph.store.memory import InMemoryStore

from agent.graph import build_graph
from agent.logging_agent import LoggingAgent
from agent.nodes import analyze_node
from agent.schemas import FollowUpConditions, UserConditions
from agent.session import invoke_session


def conditions(**changes):
    return {
        "date": None, "time": None, "place": None, "purpose": None,
        "style": None, "budget": None, "exclusions": [],
        **changes,
    }


class SessionTest(TestCase):
    def test_session_keeps_previous_results_and_updates_only_changed_fields(self):
        analysis = [
            UserConditions(**conditions(date="2026-11-21", place="성수동", style="깔끔한", budget=100000)),
            FollowUpConditions(
                **conditions(budget=80000, place="잘못 추출된 장소"),
                request_type="follow_up", changed_fields=["budget"], replace_outfit=True, reason="예산 변경",
            ),
            UserConditions(**conditions(budget=60000)),
            FollowUpConditions(
                **conditions(style="캐주얼"), request_type="new_request",
                changed_fields=[], replace_outfit=False, reason="독립 요청",
            ),
        ]
        messages = []

        def parse(prompt):
            messages.append(prompt.to_messages()[-1].content)
            return analysis[len(messages) - 1]

        llm = Mock()
        llm.with_structured_output.return_value = RunnableLambda(parse)
        store = InMemoryStore()
        plan = {"tool_plan": ["search_products", "get_product_details"]}
        products = {
            "셔츠": [{"product_id": "101", "title": "첫 셔츠"}, {"product_id": "102", "title": "다른 셔츠"}],
            "슬랙스": [{"product_id": "201", "title": "첫 슬랙스"}, {"product_id": "202", "title": "다른 슬랙스"}],
        }
        detail = {"ok": True, "data": {
            "comparison_possible": True, "comparison_basis": "총액",
            "cheapest_store": {"total": 20000},
        }}

        with patch("agent.graph.plan_node", new=lambda _: plan):
            app = build_graph()
        with (
            TemporaryDirectory() as directory,
            patch("agent.session.app", app),
            patch("agent.session._store", store),
            patch("agent.nodes.get_llm", return_value=llm),
            patch("agent.product_search.generate_search_queries", return_value={"top": "셔츠", "bottom": "슬랙스"}),
            patch("agent.product_search.search_products", side_effect=lambda query, **_: {
                "ok": True, "data": {"products": products[query]},
            }),
            patch("agent.product_search.get_product_details", return_value=detail),
        ):
            with patch("agent.session._logging_agent", LoggingAgent(Path(directory) / "events.sqlite3")):
                first = invoke_session("a", "성수동에 갈 때 10만 원으로 깔끔한 코디 추천")
                follow_up = invoke_session("a", "같은 조건에서 예산만 8만 원으로 바꾸고 다른 코디 보여줘")
                isolated = invoke_session("b", "예산 6만 원")
                new_request = invoke_session("a", "별개로 캐주얼 코디 추천")

        self.assertIn(first["user_input"], messages[1])
        summary = json.loads(messages[1].splitlines()[0].removeprefix("직전 대화 요약: "))
        self.assertEqual(first["final_answer"], summary["answer"])
        self.assertIn("첫 셔츠", messages[1])
        self.assertEqual(follow_up["conditions"], {**first["conditions"], "budget": 80000})
        self.assertEqual(follow_up["tool_results"]["selected_products"]["top"]["product"]["product_id"], "102")
        self.assertEqual(follow_up["tool_results"]["selected_products"]["bottom"]["product"]["product_id"], "202")
        self.assertEqual(follow_up["execution_history"].count("analyze"), 1)
        self.assertEqual(follow_up["replan_count"], 0)
        self.assertEqual(isolated["conditions"], conditions(budget=60000))
        self.assertNotIn("성수동", messages[2])
        self.assertEqual(new_request["conditions"], conditions(style="캐주얼"))
        self.assertEqual(set(store.get(("conversation", "a"), "latest").value), {
            "user_input", "conditions", "answer", "products", "requested_categories",
        })

    def test_explicitly_clears_conditions(self):
        llm = Mock()
        llm.with_structured_output.return_value = RunnableLambda(lambda _: FollowUpConditions(
            **conditions(), request_type="follow_up",
            changed_fields=["budget", "exclusions"], replace_outfit=False, reason="조건 해제",
        ))
        with patch("agent.nodes.get_llm", return_value=llm):
            result = analyze_node({
                "user_input": "예산 제한과 제외 조건을 해제해줘",
                "previous_turn": {
                    "conditions": conditions(place="성수동", budget=100000, exclusions=["울"]),
                },
            })
        self.assertEqual(result["conditions"], conditions(place="성수동"))
