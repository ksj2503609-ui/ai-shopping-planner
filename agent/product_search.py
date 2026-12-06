
import json

from langchain_core.prompts import ChatPromptTemplate

from agent.schemas import ProductSearchQueries
from agent.events import call_tool, publish
from tools.shopping import (
    search_products,
    get_product_details,
)


CATEGORY_KEYWORDS = {
    "top": [
        "셔츠", "남방", "블라우스", "티셔츠",
        "반팔", "긴팔", "니트", "스웨터",
        "맨투맨", "후드티", "가디건",
        "자켓", "재킷", "점퍼", "코트", "패딩",
        "shirt", "sweater", "hoodie",
        "cardigan", "jacket",
    ],
    "bottom": [
        "바지", "슬랙스", "청바지", "데님",
        "팬츠", "치마", "스커트",
        "조거", "레깅스",
        "pants", "jeans", "trousers",
        "skirt",
    ],
}

NON_CLOTHING_KEYWORDS = [
    "스팀 브러시",
    "다리미",
    "압축팩",
    "보관백",
    "수납함",
    "옷걸이",
    "바지걸이",
    "집게",
    "세탁기",
    "건조기",
    "세제",
    "섬유유연제",
    "인형",
    "커버",
    "수납",
    "보관",
    "거치대",
    "정리함",
    "세탁망",
    "의류관리기",
]

COLOR_KEYWORDS = {
    "검은색": ["검정", "블랙", "black", "흑색"],
    "흰색": ["화이트", "white", "백색"],
    "빨간색": ["레드", "red"],
    "파란색": ["블루", "blue"],
}

BLOCKING_SHOPPING_ERRORS = {
    "MISSING_API_KEY", "AUTH_ERROR", "INVALID_API_KEY",
    "QUOTA_EXCEEDED", "RATE_LIMIT", "UNAUTHORIZED",
}


def shopping_error_code(response):
    error = response.get("error")
    return error.get("code") if isinstance(error, dict) else None


def generate_search_queries(
    llm, conditions, weather_data=None
):
    """사용자 조건과 날씨를 이용해 검색어 생성."""

    structured_llm = llm.with_structured_output(
        ProductSearchQueries,
        method="json_schema",
    )

    prompt = ChatPromptTemplate.from_messages([
        (
            "system",
            """
당신은 한국 온라인 쇼핑몰의 의류 검색어 생성기입니다.

사용자 조건을 바탕으로 상의와 하의 검색어를
각각 하나씩 생성하세요.

규칙:
1. 실제 의류를 검색할 수 있는 구체적인 표현을 사용하세요.
2. 검색어에는 반드시 의류 종류를 포함하세요.
3. 사용자의 스타일과 방문 목적을 반영하세요.
4. 날씨 정보가 있으면 기온과 강수 조건을 참고하세요.
5. 날씨 정보가 없으면 날씨를 추측하지 마세요.
6. 사용자가 제외한 색상이나 소재를 검색어에 넣지 마세요.
7. 사용자가 성별을 지정하지 않았다면 남성, 여성,
   남자, 여자, 남성용, 여성용 등의 단어를
   검색어에 포함하지 마세요.
8. 성별 정보가 없을 때는 성별을 한정하지 않는
   의류 검색어를 생성하세요.
9. 상의와 하의를 구분해서 생성하세요.
10. 검색어는 한국어로 작성하세요.
11. 검색어에 반영한 조건을 reason에 한 문장으로 요약하세요.
12. 요청 카테고리와 매치 기준 의류가 주어지면 해당 카테고리의
    검색어에는 기준 의류와 어울리는 품목을 넣으세요.
    기준 의류 자체나 그 무늬를 추천 대상에 그대로 넣지 마세요.
13. 기준 의류가 있으면 styling_tip에 색상·무늬·실루엣 중 적절한
    기준을 골라 매치하는 방법과 이유를 자연스러운 한국어 한 문장으로 쓰세요.
    기준 의류의 색상 등 사용자에게서 확인되지 않은 속성이나 실제 상품의 속성을
    단정하지 마세요. 기준 의류가 없으면 null을 반환하세요.
"""
        ),
        (
            "human",
            "사용자 조건: {conditions}\n"
            "날씨 정보: {weather}"
        ),
    ])

    chain = prompt | structured_llm

    # 지나치게 긴 API 응답은 전달하지 않음
    weather_text = json.dumps(
        weather_data,
        ensure_ascii=False,
        default=str
    )[:3000] if weather_data else "정보 없음"

    result = chain.invoke({
        "conditions": json.dumps(
            conditions,
            ensure_ascii=False
        ),
        "weather": weather_text,
    })

    publish("llm.decision", decision="generate_product_queries",
            reason=result.reason, top_query=result.top_query, bottom_query=result.bottom_query)
    return {
        "top": result.top_query,
        "bottom": result.bottom_query,
        "styling_tip": result.styling_tip,
    }


def is_valid_product(product, category, exclusions):
    """상품명 기반 1차 필터링."""

    if not isinstance(product, dict):
        return False

    title = str(product.get("title") or "").lower()

    if not title:
        return False

    # 의류가 아닌 상품 제거
    if any(
        keyword in title
        for keyword in NON_CLOTHING_KEYWORDS
    ):
        return False

    # 상의/하의 카테고리 검사
    if not any(
        keyword in title
        for keyword in CATEGORY_KEYWORDS[category]
    ):
        return False

    return matching_exclusion(title, exclusions) is None


def matching_exclusion(title, exclusions):
    """기존 상품명 필터가 발견한 제외 조건을 반환한다."""
    title = title.lower()
    for exclusion in exclusions:
        exclusion = str(exclusion).lower().strip()

        if not exclusion:
            continue

        # "검은색 옷"과 같은 자연어 처리
        for color, synonyms in COLOR_KEYWORDS.items():
            if color in exclusion:
                if any(
                    word in title
                    for word in [color] + synonyms
                ):
                    return exclusion

        # 명확한 제외 단어 처리
        for word in ("가죽", "울", "모직", "데님"):
            if word in exclusion and word in title:
                return exclusion

    return None


def extract_products(response):
    """기존 쇼핑 Tool의 상품 목록 추출."""

    if not response.get("ok"):
        return []

    data = response.get("data") or {}

    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        for key in (
            "products",
            "shopping_results",
            "items",
            "results",
        ):
            value = data.get(key)

            if isinstance(value, list):
                return value

    return []


def run_product_pipeline(
    llm,
    conditions,
    weather_data=None,
    include_details=True,
    previous=None,
    replace_category=None,
    excluded_product_ids=None,
    categories=("top", "bottom"),
):
    """상품 검색, 필터링, 상세 가격 비교."""

    output = {
        "product_queries": {},
        "product_searches": {},
        "product_candidates": [],
        "get_product_details": {
            "ok": False,
            "error": "상세 조회 미실행",
            "data": [],
        },
    }

    previous = previous or {}
    search_cache = dict(previous.get("product_search_cache", {}))
    detail_cache = dict(previous.get("product_detail_cache", {}))
    excluded_candidates = dict(previous.get("excluded_candidates", {}))
    rejected = {
        category: list(ids)
        for category, ids in previous.get("rejected_product_ids", excluded_product_ids or {}).items()
    }
    prior_selection = previous.get("selected_products", {})
    replaced = prior_selection.get(replace_category, {}).get("product", {}).get("product_id")
    if replaced is not None:
        rejected.setdefault(replace_category, []).append(str(replaced))
    output.update(
        product_search_cache=search_cache,
        product_detail_cache=detail_cache,
        excluded_candidates=excluded_candidates,
        rejected_product_ids=rejected,
    )

    print("[product] 검색어 생성 시작")

    try:
        query_conditions = (
            {**conditions, "요청 카테고리": list(categories)}
            if len(categories) == 1 else conditions
        )
        if replace_category:
            query_conditions = {
                **query_conditions,
                "재계획": {
                    "변경할 카테고리": replace_category,
                    "이미 조회한 검색어": list(search_cache),
                    "요청": "사용자 조건을 유지하면서 해당 카테고리에 다른 의류 검색어를 생성하세요.",
                },
            }
        queries = generate_search_queries(llm, query_conditions, weather_data)
    except Exception as e:
        output["product_search_error"] = {
            "type": type(e).__name__,
            "message": "LLM 검색어 생성 실패",
        }
        if not previous:
            return output
        queries = previous.get("product_queries", {})

    output["styling_tip"] = queries.get("styling_tip") or previous.get("styling_tip")
    queries = {
        **queries,
        **{
            category: query
            for category, query in previous.get("product_queries", {}).items()
            if category != replace_category
        },
    }
    queries = {category: queries[category] for category in categories if category in queries}
    output["product_queries"] = queries

    print("[product] 생성된 검색어:", queries)

    budget = conditions.get("budget")
    exclusions = conditions.get("exclusions") or []

    # 1. 상의와 하의 검색
    for category, query in queries.items():
        print(f"[product] {category} 검색:", query)

        query_key = " ".join(query.split()).casefold()
        try:
            if query_key not in search_cache:
                search_cache[query_key] = call_tool(
                    "search_products", search_products, query=query, max_price=budget, limit=10,
                )
            response = search_cache[query_key]
        except Exception as e:
            response = {
                "ok": False,
                "error": {
                    "code": type(e).__name__,
                    "message": "상품 검색 호출 실패",
                },
            }

            search_cache[query_key] = response
        output["product_searches"][category] = response
        code = shopping_error_code(response)
        if code in BLOCKING_SHOPPING_ERRORS:
            output["shopping_blocked_code"] = code
            break

        if not response.get("ok"):
            print(f"[product] {category} 검색 실패")
            continue

        products = extract_products(response)

        filtered = []
        for product in products:
            if not is_valid_product(product, category, ()):
                continue
            title = str(product["title"])
            exclusion = matching_exclusion(title, exclusions)
            if exclusion is not None:
                excluded_candidates[title] = exclusion
                continue
            filtered.append(product)

        # 카테고리 정보 보존
        for product in filtered:
            item = dict(product)
            item["category"] = category
            output["product_candidates"].append(item)

        print(
            f"[product] {category}: "
            f"{len(products)}개 중 "
            f"{len(filtered)}개 후보"
        )

    output["search_products"] = {
        "ok": any(
            response.get("ok", False)
            for response in output["product_searches"].values()
        ),
        "data": {
            "queries": queries,
            "candidate_count": len(
                output["product_candidates"]
            ),
        },
    }

    if not include_details or output.get("shopping_blocked_code"):
        return output

    
    # 2. 카테고리별 상세 조회
    details = []
    selected_products = {}
    prior_candidates = previous.get("product_candidates", [])
    candidates_by_id = {
        (item["category"], str(item.get("product_id") or item.get("title"))): item
        for item in prior_candidates + output["product_candidates"]
    }
    output["product_candidates"] = list(candidates_by_id.values())
    output["search_products"]["data"]["candidate_count"] = len(candidates_by_id)

    max_attempts = 3
    stop_all = False

    for category in categories:
        if stop_all:
            break

        candidates = [
            product
            for product in output["product_candidates"]
            if (
                product["category"] == category
                and product.get("product_id")
            )
        ]

        if category != replace_category and category in prior_selection:
            candidates.insert(0, prior_selection[category]["product"])

        # 동일 상품 중복 조회 방지
        seen_ids = set(rejected.get(category, []))
        attempts = 0

        for product in candidates:
            product_id = str(product["product_id"])

            if product_id in seen_ids:
                continue

            seen_ids.add(product_id)

            cached = product_id in detail_cache
            if not cached:
                if attempts >= max_attempts:
                    continue
                attempts += 1

            if cached:
                print(f"[product] {category} 상세 조회 결과 재사용: {product_id}")
            else:
                print(f"[product] {category} 상세 조회 {attempts}/{max_attempts}: {product_id}")

            try:
                result = detail_cache[product_id] if cached else call_tool(
                    "get_product_details", get_product_details, product_id=product_id,
                )

                if not isinstance(result, dict):
                    result = {
                        "ok": False,
                        "error": {
                            "code": "INVALID_RESPONSE",
                            "message": "잘못된 반환 형태"
                        }
                    }

            except Exception as e:
                result = {
                    "ok": False,
                    "error": {
                        "code": type(e).__name__,
                        "message": "상세 조회 호출 실패"
                    }
                }

            detail_cache[product_id] = result
            details.append({
                "category": category,
                "product_id": product_id,
                "title": product.get("title"),
                "result": result
            })

            if result.get("ok"):
                data = result.get("data") or {}

                if (
                    isinstance(data, dict)
                    and data.get("comparison_possible")
                    and data.get("cheapest_store")
                ):
                    selected_products[category] = {
                        "product": product,
                        "detail": data
                    }

                    print(
                        f"[product] {category} "
                        "가격 비교 성공"
                    )
                    break

                print(
                    "[product] 가격 비교 정보 부족, "
                    "다음 후보 확인"
                )
                continue

            code = shopping_error_code(result) or "UNKNOWN"

            print(
                f"[product] 상세 조회 실패: {code}"
            )

            # 재호출로 해결하기 어려운 오류
            if code in BLOCKING_SHOPPING_ERRORS:
                print(
                    "[product] 인증 또는 호출 한도 오류, "
                    "추가 조회 중단"
                )
                output["shopping_blocked_code"] = code
                stop_all = True
                break

            # 일반 API_ERROR는 원인이 불명확하므로
            # 정해진 상한 내에서 다음 상품 확인

    # 단일 품목은 판매처 비교가 없어도 검색에서 확인한 정보를 제시한다.
    if len(categories) == 1 and not selected_products:
        category = categories[0]
        listing = next((
            product for product in output["product_candidates"]
            if product["category"] == category
            and str(product.get("product_id")) not in rejected.get(category, [])
        ), None)
        if listing:
            selected_products[category] = {"product": listing, "detail": {}, "listing_only": True}

    # 대안 조회가 실패하면 이전에 확인한 상품을 근거로 유지한다.
    if replace_category in prior_selection:
        selected_products.setdefault(replace_category, prior_selection[replace_category])

    # 3. 결과 통합
    output["selected_products"] = selected_products

    output["get_product_details"] = {
        "ok": all(category in selected_products and not selected_products[category].get("listing_only")
                  for category in categories),
        "data": details,
        "successful_categories": list(
            category for category, item in selected_products.items() if not item.get("listing_only")
        ),
        "attempt_count": len(details),
    }

    print(
        "[product] 상세 조회 총 시도:",
        len(details)
    )

    print(
        "[product] 성공 카테고리:",
        list(selected_products.keys())
    )

    return output

