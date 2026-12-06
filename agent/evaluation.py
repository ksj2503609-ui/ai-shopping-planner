"""Tool 결과를 근거로 선택한 코디의 제약 충족 여부를 판단한다."""

from math import isfinite

from agent.product_search import matching_exclusion


def _known_amount(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
        and value >= 0
    )


def _evaluate_budget(budget, selected, categories):
    amounts = {}
    for category in categories:
        detail = selected.get(category, {}).get("detail") or {}
        store = detail.get("cheapest_store") or {}
        basis = detail.get("comparison_basis")
        total = store.get("total")
        price = store.get("price")
        if basis == "총액" and _known_amount(total):
            amounts[category] = {"amount": total, "delivery_included": True}
        elif _known_amount(price):
            amounts[category] = {"amount": price, "delivery_included": False}

    subtotal = sum(item["amount"] for item in amounts.values()) if amounts else None
    all_priced = len(amounts) == len(categories)
    total_known = all_priced and all(item["delivery_included"] for item in amounts.values())
    result = {
        "budget": budget,
        "items": amounts,
        "known_subtotal": subtotal,
        "confirmed_total": subtotal if total_known else None,
        "max_additional_shipping": None,
    }
    if budget is None:
        return {**result, "status": "not_applicable", "reason": "예산 조건이 없습니다."}
    if subtotal is None:
        return {**result, "status": "unknown", "reason": "비교에 사용할 가격 정보가 없습니다."}
    if subtotal > budget:
        return {**result, "status": "not_met", "reason": "확인된 금액만으로도 예산을 초과합니다."}
    if total_known:
        return {**result, "status": "met", "reason": "배송비 포함 합계가 예산 이내입니다."}
    if all_priced:
        return {
            **result,
            "status": "unknown",
            "max_additional_shipping": budget - subtotal,
            "reason": "미확인 배송비의 합계가 이 한도 이하면 예산을 충족합니다.",
        }
    return {**result, "status": "unknown", "reason": "요청한 품목의 가격을 모두 확인해야 합니다."}


def evaluate_outfit(conditions, tool_results, categories=("top", "bottom")):
    selected = tool_results.get("selected_products") or {}
    titles = {
        category: item["product"]["title"]
        for category, item in selected.items()
        if item.get("product", {}).get("title")
    }
    weather_result = tool_results.get("get_weather") or {}
    forecast = weather_result.get("data") if weather_result.get("ok") else None
    weather_requested = bool(forecast) or all(conditions.get(key) for key in ("date", "time", "place"))
    checks = {
        "budget": _evaluate_budget(conditions.get("budget"), selected, categories),
        "weather": {
            "status": "unknown" if weather_requested else "not_applicable",
            "forecast": forecast,
            "reason": (
                "예보는 확보했지만 의류의 보온·방수 정보가 확인되지 않았습니다."
                if forecast else "요청 장소와 시각의 예보가 확인되지 않았습니다."
                if weather_requested else "날씨를 판단할 장소와 시각 조건이 없습니다."
            ),
        },
    }
    for condition, label in (("style", "스타일"), ("purpose", "방문 목적")):
        requested = conditions.get(condition)
        checks[condition] = {
            "status": "unknown" if requested else "not_applicable",
            "requested": requested,
            "reason": (
                f"확인된 상품 정보만으로 {label} 적합성을 판단하기 어렵습니다."
                if requested else f"{label} 조건이 없습니다."
            ),
        }

    exclusions = conditions.get("exclusions") or []
    matches = {}
    for category, title in titles.items():
        match = matching_exclusion(title, exclusions)
        if match is not None:
            matches[category] = match
    checks["exclusions"] = {
        "status": "not_met" if matches else "unknown" if exclusions else "not_applicable",
        "requested": exclusions,
        "matched": matches,
        "reason": (
            "상품명에서 제외 조건과 일치하는 표현을 찾았습니다."
            if matches else "상품명만으로 모든 제외 조건의 충족을 확인할 수 없습니다."
            if exclusions else "제외 조건이 없습니다."
        ),
    }

    statuses = {check["status"] for check in checks.values()}
    if "not_met" in statuses:
        status = "not_met"
    elif "search_products" not in tool_results and not selected and statuses == {"not_applicable"}:
        status = "not_applicable"
    elif (
        not set(categories).issubset(selected)
        or any(item.get("listing_only") for item in selected.values())
        or "unknown" in statuses
    ):
        status = "unknown"
    else:
        status = "met"
    return {"status": status, "checks": checks, "product_titles": titles}
