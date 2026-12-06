from unittest import TestCase

from agent.nodes import evaluate_node


def evaluate(budget, top_store, bottom_store, **conditions):
    selected = {}
    for category, title, store in (
        ("top", "블랙 셔츠", top_store),
        ("bottom", "슬랙스", bottom_store),
    ):
        if store is None:
            continue
        selected[category] = {
            "product": {"title": title},
            "detail": {
                "comparison_basis": "총액" if "total" in store else "상품가(배송비 미확인)",
                "cheapest_store": store,
            },
        }
    return evaluate_node({
        "conditions": {"budget": budget, **conditions},
        "tool_results": {"selected_products": selected},
        "execution_history": ["execute"],
    })


class EvaluateNodeTest(TestCase):
    def test_confirmed_total_at_budget_limit(self):
        result = evaluate(90000, {"total": 40000}, {"total": 50000})
        self.assertEqual(result["execution_history"], ["execute", "evaluate"])
        evaluation = result["evaluation"]
        self.assertEqual(evaluation["status"], "met")
        self.assertEqual(evaluation["checks"]["budget"]["confirmed_total"], 90000)

    def test_unknown_shipping_returns_remaining_allowance(self):
        result = evaluate(100000, {"total": 40000}, {"price": 50000})
        budget = result["evaluation"]["checks"]["budget"]
        self.assertEqual(budget["status"], "unknown")
        self.assertIsNone(budget["confirmed_total"])
        self.assertEqual(budget["known_subtotal"], 90000)
        self.assertEqual(budget["max_additional_shipping"], 10000)

    def test_known_subtotal_over_budget(self):
        result = evaluate(30000, {"price": 40000}, None)
        self.assertEqual(result["evaluation"]["status"], "not_met")

    def test_missing_price_cannot_confirm_budget_or_shipping_allowance(self):
        result = evaluate(100000, {"total": 40000}, None)
        budget = result["evaluation"]["checks"]["budget"]
        self.assertEqual(budget["status"], "unknown")
        self.assertIsNone(budget["max_additional_shipping"])

    def test_title_conflict_and_unverified_preferences(self):
        result = evaluate(100000, {"total": 40000}, {"total": 50000},
                          style="깔끔한", exclusions=["검은색 옷"])
        evaluation = result["evaluation"]
        self.assertEqual(evaluation["status"], "not_met")
        self.assertEqual(evaluation["checks"]["exclusions"]["matched"], {"top": "검은색 옷"})
        self.assertEqual(evaluation["checks"]["style"]["status"], "unknown")

    def test_forecast_is_retained_when_garment_attributes_are_unknown(self):
        forecast = {"temperature_c": 12, "precipitation_probability_pct": 60}
        result = evaluate_node({
            "conditions": {"purpose": "야외 산책", "exclusions": ["울"]},
            "tool_results": {"get_weather": {"ok": True, "data": forecast}},
        })
        checks = result["evaluation"]["checks"]
        self.assertEqual(checks["weather"]["forecast"], forecast)
        for condition in ("weather", "purpose", "exclusions"):
            self.assertEqual(checks[condition]["status"], "unknown")
