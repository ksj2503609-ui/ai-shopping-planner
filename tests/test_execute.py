
from pprint import pprint
from unittest import TestCase
from unittest.mock import Mock, call, patch

from agent.nodes import execute_node


def make_state():
    return {
        "user_input": (
            "토요일 오후 3시에 성수동 카페에 갈 건데 "
            "10만원 이하로 깔끔한 코디 추천해줘."
        ),
        "conditions": {
            "date": "2026-11-21",
            "time": "15:00",
            "place": "성수동 카페",
            "purpose": None,
            "style": "깔끔한",
            "budget": 100000,
            "exclusions": []
        },
        "tool_plan": [
            "search_places",
            "get_weather",
            "search_products",
            "get_product_details"
        ],
        "execution_history": [
            "analyze",
            "plan"
        ]
    }


class ExecuteNodeTest(TestCase):
    def test_tool_inputs_and_partial_failure(self):
        place = {"name": "성수동 카페", "latitude": 37.544, "longitude": 127.056}
        weather = {"temperature": 12, "precipitation_probability": 10}
        queries = {"top": "셔츠", "bottom": "슬랙스"}
        searches = [
            {"ok": True, "data": {"products": [
                {"product_id": "101", "title": "옥스포드 셔츠"},
                {"product_id": "102", "title": "긴팔 셔츠"},
            ]}},
            {"ok": True, "data": {"products": [
                {"product_id": "201", "title": "와이드 슬랙스"},
            ]}},
        ]
        price_comparison = {
            "comparison_possible": True,
            "comparison_basis": "총액",
            "stores": [{"total": 35000}, {"total": 39000}],
            "cheapest_store": {"total": 35000},
        }
        successful_detail = {"ok": True, "data": price_comparison}
        missing_detail = {"ok": False, "error": {"code": "NO_PRODUCT_DETAIL"}}

        for first_detail in (successful_detail, missing_detail):
            with self.subTest(first_detail_ok=first_detail["ok"]):
                state = make_state()
                state["conditions"]["time"] = "15:30"
                llm = object()
                steps = Mock()
                steps.place.return_value = {"ok": True, "data": {"places": [place]}}
                steps.grid.return_value = (61, 126)
                steps.weather.return_value = {"ok": True, "data": weather}
                steps.queries.return_value = queries
                steps.search.side_effect = searches
                steps.detail.side_effect = [first_detail, successful_detail, successful_detail]

                with (
                    patch("agent.nodes.get_llm", return_value=llm),
                    patch("agent.nodes.search_places", steps.place),
                    patch("agent.nodes.latlon_to_grid", steps.grid),
                    patch("agent.nodes.get_weather", steps.weather),
                    patch("agent.product_search.generate_search_queries", steps.queries),
                    patch("agent.product_search.search_products", steps.search),
                    patch("agent.product_search.get_product_details", steps.detail),
                ):
                    result = execute_node(state)

                expected_calls = [
                    call.place(query="성수동 카페", limit=5),
                    call.grid(37.544, 127.056),
                    call.weather(date="2026-11-21", time="15:00", location="성수동 카페", nx=61, ny=126),
                    call.queries(llm, state["conditions"], weather),
                    call.search(query="셔츠", max_price=100000, limit=10),
                    call.search(query="슬랙스", max_price=100000, limit=10),
                    call.detail(product_id="101"),
                ]
                if not first_detail["ok"]:
                    expected_calls.append(call.detail(product_id="102"))
                expected_calls.append(call.detail(product_id="201"))
                self.assertEqual(steps.mock_calls, expected_calls)

                tools = result["tool_results"]
                details = tools["get_product_details"]
                self.assertEqual(result["execution_history"], ["analyze", "plan", "execute"])
                self.assertEqual(tools["selected_place"], place)
                self.assertEqual(tools["get_weather"]["data"], weather)
                self.assertTrue(tools["search_products"]["ok"])
                self.assertTrue(details["ok"])
                self.assertEqual(details["data"][0]["result"], first_detail)
                self.assertEqual(details["attempt_count"], 2 if first_detail["ok"] else 3)
                top_id = "101" if first_detail["ok"] else "102"
                for category, product_id in (("top", top_id), ("bottom", "201")):
                    selected = tools["selected_products"][category]
                    self.assertEqual(selected["product"]["product_id"], product_id)
                    self.assertEqual(selected["detail"], price_comparison)


def main():
    result = execute_node(make_state())
    tool_results = result["tool_results"]

    print("\n===== Tool 실행 결과 =====")

    for name in (
        "search_places",
        "get_weather",
        "search_products",
        "get_product_details"
    ):
        data = tool_results.get(name)

        if data is None:
            print(f"{name}: 실행 기록 없음")
        else:
            print(
                f"{name}: "
                f"{'성공' if data.get('ok') else '실패'}"
            )

            if not data.get("ok"):
                print("  오류:", data.get("error"))

    print("\n===== 선택된 장소 =====")
    pprint(tool_results.get("selected_place"))

    print("\n===== 날씨 격자 =====")
    pprint(tool_results.get("weather_grid"))

    print("\n===== 상품 검색어 =====")
    print(tool_results.get("product_queries"))

    print("\n===== 상품 후보 =====")
    products = tool_results.get(
        "product_candidates", []
    )

    print("상품 수:", len(products))
    pprint(products[:2])

    print("\n===== 상세 조회 결과 =====")
    details = tool_results.get(
        "get_product_details", {}
    )

    print("처리 수:", len(details.get("data", [])))
    for item in details.get("data", []):
        print("\n상품 ID:", item.get("product_id"))
        print("상세 조회 결과:")
        pprint(item.get("result"))

    print("\n===== 실행 기록 =====")
    print(result["execution_history"])

    assert result["execution_history"] == [
        "analyze",
        "plan",
        "execute"
    ]

    assert "search_places" in tool_results
    assert "search_products" in tool_results

    print("\n[PASS] execute 노드 흐름 테스트 완료")


if __name__ == "__main__":
    main()
