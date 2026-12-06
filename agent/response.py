"""확인한 Tool 결과와 평가를 사용자 응답으로 변환한다."""

from math import isfinite


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _won(value):
    return f"{value:,}원" if isinstance(value, float) and not value.is_integer() else f"{int(value):,}원"


def _link(url):
    if isinstance(url, str) and url.startswith(("https://", "http://")) and not any(char.isspace() for char in url):
        return f" · {url}"
    return ""


def _product_lines(selected, conflicts):
    lines = []
    for category, label in (("top", "상의"), ("bottom", "하의")):
        item = selected.get(category)
        if not item or category in conflicts:
            continue
        product = item["product"]
        detail = item.get("detail") or {}
        title = product.get("title") or detail.get("title")
        if not title:
            continue
        lines.append(f"- {label} · {title}")
        if item.get("listing_only"):
            price = product.get("price")
            price_text = f" · 표시 상품가 {_won(price)} (배송비 미확인)" if _number(price) else ""
            seller = f" · {product['seller']}" if product.get("seller") else ""
            lines.append(
                f"  - 검색 결과에서 확인한 후보 · 판매처 가격 비교 불가{seller}{price_text}"
                f"{_link(product.get('product_url'))}"
            )
            continue

        basis = detail.get("comparison_basis")
        price_key = {"총액": "total", "상품가(배송비 미확인)": "price"}.get(basis)
        if price_key is None:
            continue
        display_basis = "배송비 포함 총액" if price_key == "total" else basis
        cheapest = detail.get("cheapest_store") or {}
        stores = [store for store in detail.get("stores", []) if _number(store.get(price_key))]
        if _number(cheapest.get(price_key)):
            seller = cheapest.get("seller") or "판매처명 미확인"
            lines.append(
                f"  - 조회된 최저가 · {seller} {_won(cheapest[price_key])} "
                f"({display_basis}){_link(cheapest.get('url'))}"
            )
        for store in sorted(stores, key=lambda store: store[price_key]):
            if store == cheapest:
                continue
            seller = store.get("seller") or "판매처명 미확인"
            lines.append(f"  - 비교 판매처 · {seller} {_won(store[price_key])}{_link(store.get('url'))}")
    return lines


def _excluded_lines(results, evaluation):
    reasons = {
        (title, f"제외 조건 일치 ({condition})")
        for title, condition in results.get("excluded_candidates", {}).items()
    }
    checks = evaluation.get("checks", {})
    titles = evaluation.get("product_titles", {})
    for category, condition in checks.get("exclusions", {}).get("matched", {}).items():
        if category in titles:
            reasons.add((titles[category], f"제외 조건 일치 ({condition})"))
    for outfit in results.get("replanned_outfits", []):
        reasons.add((" + ".join(outfit["titles"].values()), outfit["reason"]))

    details = results.get("product_detail_cache", {})
    shown = {
        (item["product"].get("title"), str(item["product"].get("product_id")))
        for item in results.get("selected_products", {}).values()
        if item.get("listing_only")
    }
    for product in results.get("product_candidates", []):
        result = details.get(str(product.get("product_id")))
        title = product.get("title")
        if not title or not result or (title, str(product.get("product_id"))) in shown:
            continue
        if result.get("ok"):
            data = result.get("data") or {}
            if not (data.get("comparison_possible") and data.get("cheapest_store")):
                reasons.add((title, "판매처 가격 비교에 필요한 정보 부족"))
        else:
            error = result.get("error")
            if isinstance(error, dict) and error.get("code") == "NO_PRODUCT_DETAIL":
                reasons.add((title, "상품 상세정보 확인 불가"))
    return [f"- {title} · {reason}" for title, reason in sorted(reasons)]


def render_recommendation(results, evaluation, stop_reason=None):
    checks = evaluation.get("checks", {})
    conflicts = checks.get("exclusions", {}).get("matched", {})
    products = _product_lines(results.get("selected_products", {}), conflicts)
    sections = [stop_reason] if stop_reason else []
    styling_tip = results.get("styling_tip")
    if styling_tip:
        sections.append(f"코디 팁\n{styling_tip}")
    if products:
        heading = {
            "met": "추천 코디",
            "not_met": "조회한 상품과 가격 참고 정보",
        }.get(evaluation.get("status"), "확인된 상품 후보")
        sections.append("\n".join([heading, *products]))
    elif not stop_reason:
        sections.append("추천할 상품을 확인하지 못했습니다. 원하는 스타일이나 예산을 알려주시면 후보를 다시 찾을 수 있어요.")

    budget = checks.get("budget", {})
    budget_lines = []
    if _number(budget.get("confirmed_total")):
        budget_lines.append(f"배송비 포함 코디 합계 {_won(budget['confirmed_total'])}")
    elif _number(budget.get("known_subtotal")):
        budget_lines.append(f"확인된 금액 소계 {_won(budget['known_subtotal'])}")
    if _number(budget.get("budget")):
        budget_lines.append(f"예산 {_won(budget['budget'])} · {budget['reason']}")
    if _number(budget.get("max_additional_shipping")):
        budget_lines.append(f"예산을 충족하는 미확인 배송비 합계는 {_won(budget['max_additional_shipping'])} 이하입니다.")
    if budget_lines:
        if conflicts:
            budget_lines.insert(0, "제외 상품을 포함한 평가 조합의 금액")
        sections.append("\n".join(budget_lines))

    place = results.get("selected_place") or {}
    if place.get("name"):
        address = f" · {place['address']}" if place.get("address") else ""
        sections.append(f"방문 장소 · {place['name']}{address}{_link(place.get('place_url'))}")

    weather = checks.get("weather", {})
    forecast = weather.get("forecast") or {}
    readings = []
    for key, label, unit in (
        ("temperature_c", "기온", "°C"),
        ("precipitation_probability_pct", "강수확률", "%"),
        ("wind_speed_mps", "풍속", "m/s"),
    ):
        if _number(forecast.get(key)):
            readings.append(f"{label} {forecast[key]:g}{unit}")
    if readings:
        source = forecast.get("forecast_source") or "날씨 Tool"
        when = " ".join(str(forecast[key]) for key in ("date", "time") if forecast.get(key))
        sections.append(" · ".join(filter(None, [source, when, *readings])))

    uncertainty = []
    for key, label in (("weather", "날씨"), ("style", "스타일"), ("purpose", "방문 목적"), ("exclusions", "제외 조건")):
        check = checks.get(key, {})
        if check.get("status") == "unknown":
            uncertainty.append(f"- {label} · {check['reason']}")
    if uncertainty:
        sections.append("\n".join(["추가 확인이 필요한 조건", *uncertainty]))

    excluded = _excluded_lines(results, evaluation)
    if excluded:
        sections.append("\n".join(["제외한 후보와 사유", *excluded]))
    if products:
        sections.append("가격은 조회 시점의 판매처 표시 기준입니다. 구매 전에 색상·사이즈·재고와 최종 결제금액을 확인하세요.")
    return "\n\n".join(sections)
