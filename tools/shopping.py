"""SerpApi 쇼핑 Tool: 검색 및 상품별 판매처 가격 비교.

환경 변수: SERPAPI_KEY (프로젝트 루트의 .env에서 로드)
설치: pip install requests python-dotenv
주의: 한국 상품의 상세정보/옵션/가격은 API에서 누락될 수 있음.
"""
from __future__ import annotations

import os
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()

API_URL = "https://serpapi.com/search.json"
DEFAULT_TIMEOUT = 30


def _fail(code: str, message: str) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message}}


def _request(engine: str, **params: Any) -> dict[str, Any]:
    """외부 요청; 내부에서만 예외를 발생시키고 공개 Tool에서 처리."""
    api_key = os.getenv("SERPAPI_KEY", "").strip()
    if not api_key:
        raise ValueError("MISSING_API_KEY")
    response = requests.get(
        API_URL,
        params={"engine": engine, "api_key": api_key, "gl": "kr", "hl": "ko", **params},
        timeout=DEFAULT_TIMEOUT,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("INVALID_RESPONSE")
    return payload


def _safe_request(engine: str, **params: Any) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    try:
        payload = _request(engine, **params)
        if payload.get("error"):
            search_info = payload.get("search_information")
            if (
                engine == "google_product"
                and isinstance(search_info, dict)
                and search_info.get("product_results_state") == "Fully empty"
            ):
                return None, _fail("NO_PRODUCT_DETAIL", "상품 상세정보를 조회할 수 없습니다. 다른 상품을 시도하세요.")
            return None, _fail("API_RESPONSE_ERROR", "쇼핑 API가 HTTP 성공 응답에 오류를 반환했습니다.")
        return payload, None
    except ValueError as exc:
        if str(exc) == "MISSING_API_KEY":
            return None, _fail("MISSING_API_KEY", "SERPAPI_KEY 환경변수가 없습니다.")
        return None, _fail("INVALID_RESPONSE", "쇼핑 API 응답을 해석할 수 없습니다.")
    except requests.Timeout:
        return None, _fail("API_TIMEOUT", "쇼핑 API 응답 시간이 초과되었습니다.")
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "unknown"
        if status in (401, 403):
            return None, _fail("AUTH_ERROR", f"쇼핑 API 인증 또는 권한 오류(HTTP {status})")
        if status == 429:
            return None, _fail("RATE_LIMIT", "쇼핑 API 호출 속도 제한 또는 검색 한도 초과(HTTP 429)")
        if status == 400:
            return None, _fail("BAD_REQUEST", "쇼핑 API가 요청값을 거부했습니다(HTTP 400).")
        return None, _fail("API_ERROR", f"쇼핑 API HTTP 오류({status})")
    except requests.RequestException:
        return None, _fail("API_CONNECTION_ERROR", "쇼핑 API 연결에 실패했습니다.")


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def search_products(query: str, max_price: int | None = None, limit: int = 10) -> dict[str, Any]:
    """옷 후보 검색. 검색 API의 가격을 로컬에서 필터링한다.

    max_price는 검색 결과에 표시된 상품가 기준이며 배송비는 제외.
    """
    if not isinstance(query, str) or not query.strip():
        return _fail("INVALID_INPUT", "상품 검색어를 입력하세요.")
    if max_price is not None and (not isinstance(max_price, int) or isinstance(max_price, bool) or max_price < 0):
        return _fail("INVALID_INPUT", "max_price는 0 이상의 정수여야 합니다.")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 40:
        return _fail("INVALID_INPUT", "limit는 1~40 사이의 정수여야 합니다.")

    raw, error = _safe_request("google_shopping", q=query.strip())
    if error:
        return error
    items = []
    for item in raw.get("shopping_results", []) or []:
        if not isinstance(item, dict):
            continue
        price = _number(item.get("extracted_price"))
        if max_price is not None and (price is None or price > max_price):
            continue
        items.append({
            "product_id": str(item.get("product_id")) if item.get("product_id") is not None else None,
            "title": item.get("title"),
            "price": price,
            "price_text": item.get("price"),
            "currency": "KRW" if price is not None else None,
            "seller": item.get("source"),
            "image_url": item.get("thumbnail"),
            "product_url": item.get("link") or item.get("product_link"),
            "multiple_sources": bool(item.get("multiple_sources")),
        })
        if len(items) >= limit:
            break
    if not items:
        return _fail("NO_RESULT", "조건에 맞는 의류 검색 결과가 없습니다.")
    return {"ok": True, "data": {"query": query.strip(), "products": items, "count": len(items), "price_basis": "상품가(배송비 미포함)"}}


def get_product_details(product_id: str) -> dict[str, Any]:
    """구글 상품 ID에 대한 판매처 목록과 가격 비교용 데이터를 반환.

    전체 총액이 있는 판매처끼리 우선 비교하고, 없으면 상품가끼리 비교.
    사이즈/색상/상태 일치 여부는 검증하지 않음.
    """
    if not str(product_id).strip() or not str(product_id).strip().isdigit():
        return _fail("INVALID_INPUT", "숫자로 된 product_id가 필요합니다.")
    raw, error = _safe_request("google_product", product_id=str(product_id).strip(), offer_view="true")
    if error:
        return error
    product = raw.get("product_results") or {}
    if not isinstance(product, dict) or not product:
        return _fail("NO_PRODUCT_DETAIL", "상품 상세정보를 조회할 수 없습니다. 다른 상품을 시도하세요.")

    stores = []
    for store in product.get("stores", []) or []:
        if not isinstance(store, dict):
            continue
        total = _number(store.get("extracted_total"))
        price = _number(store.get("extracted_price"))
        stores.append({
            "seller": store.get("name"),
            "price": price,
            "total": total,
            "price_text": store.get("price"),
            "total_text": store.get("total"),
            "shipping_text": store.get("shipping"),
            "url": store.get("link"),
        })

    with_total = [s for s in stores if s["total"] is not None]
    with_price = [s for s in stores if s["price"] is not None]
    group = with_total if len(with_total) >= 2 else with_price if len(with_price) >= 2 else []
    price_basis = "총액" if group is with_total else "상품가(배송비 미확인)" if group else None
    cheapest = min(group, key=lambda s: s["total"] if price_basis == "총액" else s["price"]) if group else None

    return {"ok": True, "data": {
        "product_id": str(product_id).strip(),
        "title": product.get("title"),
        "stores": stores,
        "store_count": len(stores),
        "comparison_possible": bool(group),
        "comparison_basis": price_basis,
        "cheapest_store": cheapest,
        "currency": "KRW",
        "caution": "검색 결과에 표시된 가격만 비교했습니다. 상품 모델·색상·사이즈·상태·재고 및 최종 결제금액을 별도로 확인해야 합니다.",
    }}
