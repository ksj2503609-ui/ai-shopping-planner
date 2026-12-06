from unittest import TestCase
from unittest.mock import Mock, patch

from langchain_core.runnables import RunnableLambda

from agent.graph import build_graph
from agent.nodes import evaluate_node, respond_node
from agent.schemas import AnalyzedConditions, ProductSearchQueries, ToolPlan


def selection(title, basis, **amounts):
    best = {"seller": "가게 A", "url": "https://example.com/shop", **amounts}
    second = {"seller": "가게 B", **{key: value + 5000 for key, value in amounts.items()}}
    return {
        "product": {"title": title},
        "detail": {"comparison_basis": basis, "cheapest_store": best, "stores": [second, best]},
    }


class RespondTest(TestCase):
    def test_top_request_keeps_search_candidate_when_detail_is_empty(self):
        outputs = {
            AnalyzedConditions: AnalyzedConditions(
                date="2026-11-22", time="14:00", place=None, purpose="생일 파티",
                style=None, budget=None, exclusions=[], reason="상의만 요청",
                requested_category="top", styling_reference="꽃무늬 치마",
            ),
            ToolPlan: ToolPlan(tool_names=["search_products", "get_product_details"], reason="상의 조회"),
            ProductSearchQueries: ProductSearchQueries(
                top_query="아이보리 무지 블라우스", bottom_query="꽃무늬 치마", reason="치마와 맞출 상의",
                styling_tip="꽃무늬 치마에는 무지 상의를 매치하면 치마의 패턴이 돋보여요.",
            ),
        }
        client = Mock()
        client.with_structured_output.side_effect = lambda schema, **_: RunnableLambda(lambda _: outputs[schema])
        listing = {"product_id": "101", "title": "아이보리 무지 블라우스", "price": 29000}
        with (
            patch("agent.nodes.get_llm", return_value=client),
            patch("agent.product_search.search_products", return_value={
                "ok": True, "data": {"products": [listing]},
            }) as search,
            patch("agent.product_search.get_product_details", return_value={
                "ok": False, "error": {"code": "NO_PRODUCT_DETAIL"},
            }),
        ):
            result = build_graph().invoke({
                "user_input": "일요일 오후 2시 생일 파티에 꽃무늬 치마에 어울리는 상의 추천해줘",
            })
        search.assert_called_once_with(query="아이보리 무지 블라우스", max_price=None, limit=10)
        self.assertEqual(result["requested_categories"], ["top"])
        self.assertNotIn("replan", result["execution_history"])
        self.assertIn("아이보리 무지 블라우스", result["final_answer"])
        self.assertIn("29,000원", result["final_answer"])
        self.assertIn("판매처 가격 비교 불가", result["final_answer"])
        self.assertIn("코디 팁\n꽃무늬 치마에는 무지 상의를 매치하면", result["final_answer"])
        self.assertNotIn("제외한 후보와 사유", result["final_answer"])

    def test_shows_seller_prices_forecast_and_exclusion_evidence(self):
        state = {
            "conditions": {"budget": 100000, "style": "깔끔한"},
            "tool_results": {
                "selected_products": {
                    "top": selection("옥스포드 셔츠", "총액", total=35000),
                    "bottom": selection("와이드 슬랙스", "총액", total=45000),
                },
                "selected_place": {"name": "성수동 카페", "place_url": "https://example.com/place"},
                "get_weather": {"ok": True, "data": {
                    "date": "2026-11-21", "time": "15:00", "forecast_source": "기상청 단기예보",
                    "temperature_c": 12, "precipitation_probability_pct": 60,
                }},
                "excluded_candidates": {"블랙 셔츠": "검은색 옷"},
                "replanned_outfits": [{"titles": {"top": "이전 셔츠"}, "reason": "예산 초과"}],
                "product_candidates": [{"title": "상세 없는 셔츠", "product_id": "1"}],
                "product_detail_cache": {"1": {"ok": False, "error": {"code": "NO_PRODUCT_DETAIL"}}},
            },
        }
        result = respond_node({**state, **evaluate_node(state)})
        answer = result["final_answer"]
        for text in (
            "상의 · 옥스포드 셔츠", "조회된 최저가 · 가게 A 35,000원", "비교 판매처 · 가게 B 40,000원",
            "배송비 포함 코디 합계 80,000원", "성수동 카페", "기상청 단기예보 · 2026-11-21 15:00",
            "기온 12°C", "강수확률 60%", "보온·방수", "블랙 셔츠 · 제외 조건 일치",
            "이전 셔츠 · 예산 초과", "상세 없는 셔츠 · 상품 상세정보 확인 불가",
        ):
            self.assertIn(text, answer)
        self.assertEqual(result["execution_history"], ["evaluate", "respond"])

    def test_unknown_shipping_shows_allowance_without_confirming_total(self):
        state = {
            "conditions": {"budget": 100000},
            "tool_results": {"selected_products": {
                "top": selection("셔츠", "총액", total=40000),
                "bottom": selection("슬랙스", "상품가(배송비 미확인)", price=50000),
            }},
        }
        answer = respond_node({**state, **evaluate_node(state)})["final_answer"]
        self.assertIn("확인된 금액 소계 90,000원", answer)
        self.assertIn("미확인 배송비 합계는 10,000원 이하", answer)
        self.assertNotIn("배송비 포함 코디 합계", answer)
