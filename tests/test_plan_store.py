from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from agent.plan_store import PlanStore


def generated_plan(day="2026-11-21", start="15:00"):
    return {
        "run_id": "run-1",
        "conditions": {"date": day, "time": start, "place": "성수동", "budget": 100000},
        "final_answer": "옥스포드 셔츠와 슬랙스",
        "tool_results": {"selected_products": {
            "top": {
                "product": {"product_id": "1", "title": "옥스포드 셔츠"},
                "detail": {"comparison_basis": "총액", "cheapest_store": {"total": 35000}},
            },
            "bottom": {"product": {"product_id": "2", "title": "슬랙스"}},
        }},
    }


class PlanStoreTest(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.path = Path(directory) / "plans.sqlite3"
        self.store = PlanStore(self.path)

    def test_save_and_read_after_reopening(self):
        saved = self.store.save_plan(generated_plan(), end_time="16:00")
        self.assertEqual(saved["overlaps"], [])
        plan = saved["plan"]
        reopened = PlanStore(self.path)
        self.assertEqual(reopened.get_plan(plan["id"]), plan)
        self.assertEqual(plan["products"]["top"]["total"], 35000)
        self.assertEqual(plan["answer"], "옥스포드 셔츠와 슬랙스")
        self.assertEqual(plan["date"], "2026-11-21")
        self.assertEqual(plan["start_time"], "15:00")
        self.assertEqual(plan["end_time"], "16:00")
        self.assertEqual(plan["place"], "성수동")
        self.assertTrue(plan["created_at"])
        self.assertEqual(reopened.list_plans()[0]["product_titles"], {
            "top": "옥스포드 셔츠", "bottom": "슬랙스",
        })
        self.assertIsNone(reopened.get_plan(999))

    def test_overlap_is_reported_but_save_succeeds(self):
        first = self.store.save_plan(generated_plan(), end_time="16:00")["plan"]
        overlap = self.store.save_plan(generated_plan(start="15:30"), end_time="15:45")
        self.assertEqual([plan["id"] for plan in overlap["overlaps"]], [first["id"]])
        self.assertEqual(self.store.get_plan(overlap["plan"]["id"]), overlap["plan"])
        point = self.store.save_plan(generated_plan(start="15:20"))
        self.assertEqual([plan["id"] for plan in point["overlaps"]], [first["id"]])
        self.assertEqual(self.store.save_plan(generated_plan(start="16:00"))["overlaps"], [])
        same_point = self.store.save_plan(generated_plan(start="16:00"))
        self.assertEqual(len(same_point["overlaps"]), 1)
        self.assertEqual(self.store.save_plan(generated_plan("2026-11-22"))["overlaps"], [])
        self.assertEqual(self.store.save_plan(generated_plan(start=None))["overlaps"], [])

    def test_invalid_date_time_and_missing_products(self):
        for day, start, end in (
            (None, "15:00", None),
            ("2026-02-30", "15:00", None),
            ("2026-11-21", "25:00", None),
            ("2026-11-21", "15:00", "14:00"),
            ("2026-11-21", None, "16:00"),
        ):
            with self.subTest(day=day, start=start, end=end), self.assertRaises(ValueError):
                self.store.save_plan(generated_plan(day, start), end_time=end)
        with self.assertRaisesRegex(ValueError, "추천 상품"):
            self.store.save_plan({"conditions": {"date": "2026-11-21"}})
        self.assertEqual(self.store.list_plans(), [])

    def test_concurrent_saves_report_existing_overlap(self):
        with ThreadPoolExecutor(max_workers=2) as threads:
            first = threads.submit(self.store.save_plan, generated_plan())
            second = threads.submit(self.store.save_plan, generated_plan())
            counts = [len(future.result()["overlaps"]) for future in (first, second)]
        self.assertEqual(sorted(counts), [0, 1])
        self.assertEqual(len(self.store.list_plans()), 2)

    def test_update_schedule_and_show_only_other_overlaps(self):
        first = self.store.save_plan(generated_plan(), end_time="16:00")["plan"]
        other = self.store.save_plan(generated_plan("2026-11-22", "15:30"))["plan"]
        updated = self.store.update_plan(first["id"], date="2026-11-22", place="강남")
        plan = updated["plan"]
        self.assertEqual([item["id"] for item in updated["overlaps"]], [other["id"]])
        self.assertEqual(plan, {**first, "date": "2026-11-22", "place": "강남"})
        self.assertEqual(self.store.get_plan(first["id"]), plan)
        self.assertEqual(self.store.list_plans()[0]["place"], "강남")

    def test_invalid_update_is_rolled_back_and_explicit_null_clears_time(self):
        first = self.store.save_plan(generated_plan(), end_time="16:00")["plan"]
        with self.assertRaises(ValueError):
            self.store.update_plan(first["id"], start_time="17:00")
        self.assertEqual(self.store.get_plan(first["id"]), first)
        updated = self.store.update_plan(first["id"], start_time=None, end_time=None)
        self.assertIsNone(updated["plan"]["start_time"])
        self.assertIsNone(updated["plan"]["end_time"])
        self.assertIsNone(self.store.update_plan(999, place="강남"))

    def test_delete_removes_only_selected_plan(self):
        first = self.store.save_plan(generated_plan())["plan"]
        other = self.store.save_plan(generated_plan())["plan"]
        self.assertTrue(self.store.delete_plan(first["id"]))
        self.assertFalse(self.store.delete_plan(first["id"]))
        reopened = PlanStore(self.path)
        self.assertIsNone(reopened.get_plan(first["id"]))
        self.assertEqual(reopened.get_plan(other["id"]), other)
        self.assertEqual([plan["id"] for plan in reopened.list_plans()], [other["id"]])
