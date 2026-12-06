
from unittest.mock import patch

from agent.product_search import run_product_pipeline


class FakeLLM:
    pass


def fake_queries(llm, conditions, weather_data):
    return {
        "top": "미니멀 셔츠",
        "bottom": "미니멀 슬랙스",
    }


def fake_search(query, max_price=None, limit=10):
    if "셔츠" in query:
        products = [
            {
                "product_id": "top1",
                "title": "미니멀 옥스포드 셔츠",
                "price": 49000,
            },
            {
                "product_id": "top2",
                "title": "베이직 긴팔 셔츠",
                "price": 39000,
            },
        ]
    else:
        products = [
            {
                "product_id": "bottom1",
                "title": "와이드 슬랙스",
                "price": 45000,
            }
        ]

    return {
        "ok": True,
        "data": {"products": products},
    }


def fake_details(product_id):
    if product_id == "top1":
        return {
            "ok": False,
            "error": {
                "code": "API_ERROR",
                "message": "상세 조회 실패",
            },
        }

    return {
        "ok": True,
        "data": {
            "comparison_possible": True,
            "cheapest_store": {
                "seller": "테스트 쇼핑몰",
                "total": 35000,
            },
        },
    }


def main():
    conditions = {
        "style": "깔끔한",
        "budget": 100000,
        "exclusions": [],
    }

    with (
        patch(
            "agent.product_search.generate_search_queries",
            side_effect=fake_queries
        ),
        patch(
            "agent.product_search.search_products",
            side_effect=fake_search
        ),
        patch(
            "agent.product_search.get_product_details",
            side_effect=fake_details
        ),
    ):
        result = run_product_pipeline(
            llm=FakeLLM(),
            conditions=conditions,
            include_details=True,
        )

    selected = result["selected_products"]
    details = result["get_product_details"]

    print("\n===== 테스트 결과 =====")

    print(
        "선택된 상의:",
        selected["top"]["product"]["title"]
    )

    print(
        "선택된 하의:",
        selected["bottom"]["product"]["title"]
    )

    print(
        "상세 조회 시도:",
        details["attempt_count"]
    )

    assert selected["top"]["product"]["product_id"] == "top2"
    assert selected["bottom"]["product"]["product_id"] == "bottom1"
    assert details["attempt_count"] == 3
    assert details["ok"] is True

    print("\n[PASS] 후보 대체 조회 테스트 성공")


if __name__ == "__main__":
    main()
