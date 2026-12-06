
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate

from agent.state import AgentState
from agent.schemas import AnalyzedConditions, FollowUpConditions, ToolPlan
from agent.events import call_tool, publish
from agent.product_search import run_product_pipeline
from agent.evaluation import evaluate_outfit
from agent.response import render_recommendation

from tools.location import search_places
from tools.weather import get_weather
from tools.shopping import search_products, get_product_details
from tools.coordinates import latlon_to_grid


load_dotenv()

MAX_REPLANS = 3

GENERAL_CHAT_PATTERNS = (
    "안녕", "안녕하세요", "고마워", "감사", "반가워",
    "너는 어떤", "무슨 기능", "도와줄", "할 수 있어",
)


def is_general_chat(state: AgentState) -> bool:
    if state.get("intent") == "general_chat":
        return True
    user_input = str(state.get("user_input") or "")
    lowered = user_input.lower()
    return any(pattern in lowered for pattern in GENERAL_CHAT_PATTERNS)


class MissingGmsKeyError(ValueError):
    pass


def add_history(state: AgentState, node_name: str):
    history = state.get("execution_history", [])
    return history + [node_name]



def get_llm():
    gms_key = os.getenv("GMS_KEY")

    if not gms_key:
        raise MissingGmsKeyError("GMS_KEY가 설정되지 않았습니다.")

    return ChatOpenAI(
        model="gpt-4.1-mini",
        api_key=gms_key,
        base_url="https://gms.ssafy.io/gmsapi/api.openai.com/v1/",
        temperature=0
    )



# 1. 사용자 요청 분석
def analyze_node(state: AgentState) -> dict:
    print("[analyze] 사용자 요청 분석 시작")

    llm = get_llm()

    previous_turn = state.get("previous_turn")
    structured_llm = llm.with_structured_output(
        FollowUpConditions if previous_turn else AnalyzedConditions,
        method="json_schema"
    )

    prompt = ChatPromptTemplate.from_messages([
        (
            "system",
            """
            당신은 패션 쇼핑 플래너의 사용자 요청 분석기입니다.

            사용자 요청에서 다음 정보를 추출하세요.
            - date: 방문 날짜
            - time: 방문 시간
            - place: 방문 장소
            - purpose: 방문 목적
            - style: 선호 스타일
            - budget: 전체 코디 예산
            - exclusions: 제외 조건

            규칙:
            1. 사용자 요청에 없는 조건은 추측하지 마세요.
            2. 상대 날짜는 오늘 날짜를 기준으로 계산하세요.
            3. 날짜는 YYYY-MM-DD 형식으로 작성하세요.
            4. 시간은 HH:MM 형식으로 작성하세요.
            5. 예산은 원 단위 정수로 작성하세요.
            6. 제외 조건이 없으면 빈 리스트를 반환하세요.
            7. 날씨와 실제 상품 정보는 추측하지 마세요.
            8. place는 주소나 검색 가능한 지역명/장소명만 넣고, '카페에 갈', '식당 방문' 같은 목적은 purpose에 넣으세요.
            9. intent는 코디 추천 요청이면 outfit_request, 인사나 일반 대화면 general_chat으로 반환하세요.
            10. 조건 추출의 근거를 reason에 한 문장으로 요약하세요.
            10. requested_category에는 추천받으려는 품목만 표시하세요.
               예: '꽃무늬 치마에 어울리는 상의'는 top입니다.
               전체 코디를 요청하면 outfit, 후속 요청에서 품목을 생략하면 null입니다.

            오늘 날짜: {today}
            """
        ),
        (
            "human",
            "직전 대화 요약: {previous_turn}\n"
            "현재 사용자 요청: {user_input}\n"
            "{follow_up_rules}",
        )
    ])

    chain = prompt | structured_llm

    today = datetime.now(
        ZoneInfo("Asia/Seoul")
    ).date().isoformat()

    result = chain.invoke({
        "today": today,
        "user_input": state["user_input"],
        "previous_turn": json.dumps(previous_turn, ensure_ascii=False) if previous_turn else "없음",
        "follow_up_rules": (
            "직전 대화와 이어지는 요청은 follow_up, 독립적인 새 요청은 new_request로 분류하세요. "
            "follow_up이면 현재 요청이 직접 변경하거나 해제한 항목만 changed_fields에 넣으세요. "
            "해제한 단일 조건은 null, 전체 제외 조건 해제는 빈 리스트를 반환하세요. "
            "제외 조건을 추가하거나 일부만 해제했다면 이전 조건을 참고해 갱신된 전체 목록을 반환하세요. "
            "다른 코디를 명시적으로 원할 때만 replace_outfit을 true로 표시하세요. "
            "new_request이면 이전 조건을 사용하지 마세요."
            if previous_turn else ""
        ),
    })

    conditions = result.model_dump()
    intent = conditions.pop("intent", None)
    if is_general_chat({"user_input": state["user_input"]}):
        intent = "general_chat"
    reason = conditions.pop("reason", "")
    category = conditions.pop("requested_category", None)
    reference = conditions.pop("styling_reference", None)
    request_type = "new_request"
    changed_fields = []
    previous_outfit_ids = {}
    if previous_turn:
        request_type = conditions.pop("request_type")
        changed_fields = conditions.pop("changed_fields")
        replace_outfit = conditions.pop("replace_outfit")
        if request_type == "follow_up":
            conditions = {
                **previous_turn["conditions"],
                **{field: conditions[field] for field in changed_fields},
            }
            if replace_outfit:
                previous_outfit_ids = {
                    category: [product["product_id"]]
                    for category, product in previous_turn["products"].items()
                    if product.get("product_id")
                }

    publish(
        "llm.decision", decision="analyze_request", reason=reason,
        request_type=request_type, changed_fields=changed_fields,
        extracted_fields=[key for key, value in conditions.items() if value not in (None, [])],
    )
    print("[analyze] 분석 완료")
    print(conditions)

    categories = (
        [category] if category in ("top", "bottom")
        else previous_turn.get("requested_categories", ["top", "bottom"])
        if category is None and request_type == "follow_up" else ["top", "bottom"]
    )
    if reference:
        conditions["styling_reference"] = reference
    elif category == "outfit" or (category and previous_turn and categories != previous_turn.get("requested_categories")):
        conditions.pop("styling_reference", None)
    update = {
        "intent": intent,
        "conditions": conditions,
        "requested_categories": categories,
        "execution_history": add_history(
            state, "analyze"
        )
    }
    if previous_outfit_ids:
        update["previous_outfit_ids"] = previous_outfit_ids
    return update


# 2. Tool 실행 계획 (아직 임시)

def plan_node(state: AgentState) -> dict:
    print("[plan] Tool 실행 계획 수립 시작")

    conditions = state.get("conditions", {})

    if is_general_chat(state):
        publish("llm.decision", decision="select_tools", reason="코디 추천 요청이 아니므로 Tool을 호출하지 않습니다.", tools=[])
        return {
            "tool_plan": [],
            "tool_plan_reason": "일반 대화 요청으로 Tool을 호출하지 않습니다.",
            "execution_history": add_history(state, "plan"),
        }

    llm = get_llm()

    structured_llm = llm.with_structured_output(
        ToolPlan,
        method="json_schema"
    )

    prompt = ChatPromptTemplate.from_messages([
        (
            "system",
            """
            당신은 AI 패션 쇼핑 플래너의 Tool 계획 Agent입니다.

            사용자 조건을 분석하여 필요한 Tool을 선택하세요.

            사용 가능한 Tool:

            1. search_places
            - 장소명으로 위치와 좌표 검색
            - 장소 정보가 있을 때 사용

            2. get_weather
            - 방문 날짜, 시간, 장소의 날씨 조회
            - date, time, place가 모두 있을 때 사용
            - search_places보다 나중에 실행

            3. search_products
            - 의류 상품 검색
            - 코디 추천 요청에 사용

            4. get_product_details
            - 검색된 상품의 상세정보와 가격 비교
            - search_products 이후에 사용

            규칙:
            1. 필요한 Tool만 선택하세요.
            2. 존재하지 않는 Tool을 선택하지 마세요.
            3. 같은 Tool을 중복 선택하지 마세요.
            4. 의존성을 고려하여 실행 순서를 정하세요.
            5. 장소가 없으면 search_places를 선택하지 마세요.
            6. 날짜, 시간, 장소 중 하나라도 없으면
            get_weather를 선택하지 마세요.
            7. 상품 상세 조회는 상품 검색 이후에 수행하세요.
            8. 선택 이유를 한국어로 작성하세요.
            """
        ),
        (
            "human",
            "사용자 조건: {conditions}"
        )
    ])

    chain = prompt | structured_llm

    result = chain.invoke({
        "conditions": conditions
    })
    publish("llm.decision", decision="select_tools", reason=result.reason, tools=result.tool_names)

    # LLM 결과를 실제 실행 가능한 순서로 정리
    selected = set(result.tool_names)
    # 코디 추천 서비스의 필수 Tool
    selected.add("search_products")
    selected.add("get_product_details")

    has_place = bool(conditions.get("place"))
    has_weather_info = all(
        conditions.get(key)
        for key in ("date", "time", "place")
    )

    if not has_place:
        selected.discard("search_places")

    if not has_weather_info:
        selected.discard("get_weather")

    # 의존성 보정
    if "get_weather" in selected:
        selected.add("search_places")

    if "get_product_details" in selected:
        selected.add("search_products")

    # 실제 Tool 호출 시 적용할 기본 실행 순서
    tool_order = [
        "search_places",
        "get_weather",
        "search_products",
        "get_product_details"
    ]

    tool_plan = [
        tool
        for tool in tool_order
        if tool in selected
    ]

    print("[plan] 계획 수립 완료")
    print("선택된 Tool:", tool_plan)
    print("LLM 선택 이유:", result.reason)

    return {
        "tool_plan": tool_plan,
        "tool_plan_reason": result.reason,
        "execution_history": add_history(
            state, "plan"
        )
    }



# 3. Tool 실행 (아직 임시)
def execute_node(state: AgentState) -> dict:
    print("[execute] Tool 실행 시작")

    conditions = state.get("conditions", {})
    tool_plan = state.get("tool_plan", [])

    results = {}

    def run_tool(name, func, **kwargs):
        print(f"[execute] {name} 호출")

        try:
            result = call_tool(name, func, **kwargs)

            if not isinstance(result, dict):
                result = {
                    "ok": False,
                    "error": "Tool 반환값이 dict가 아닙니다."
                }

        except Exception as e:
            # API 키 등이 오류 메시지에 포함되지 않도록
            # 예외 유형만 기록
            result = {
                "ok": False,
                "error": f"{type(e).__name__}: Tool 호출 실패"
            }

        results[name] = result

        if result.get("ok"):
            print(f"[execute] {name} 성공")
        else:
            print(f"[execute] {name} 실패")

        return result

    # 1. 장소 검색
    selected_place = None

    if "search_places" in tool_plan:
        place_name = conditions.get("place")

        if place_name:
            location_result = run_tool(
                "search_places",
                search_places,
                query=place_name,
                limit=5
            )

            if location_result.get("ok"):
                data = location_result.get("data") or {}
                places = data.get("places", [])

                if places:
                    # 임시 정책: 검색 결과의 첫 번째 장소
                    selected_place = places[0]
                    results["selected_place"] = selected_place
                else:
                    results["place_selection_error"] = (
                        "검색된 장소가 없습니다."
                    )

    # 2. 날씨 조회
    if "get_weather" in tool_plan:
        date = conditions.get("date")
        time = conditions.get("time")

        if not date or not time:
            results["get_weather"] = {
                "ok": False,
                "error": "날짜 또는 시간 정보가 없습니다."
            }

        elif not selected_place:
            results["get_weather"] = {
                "ok": False,
                "error": "날씨 조회에 필요한 장소가 없습니다."
            }

        else:
            try:
                # 카카오 로컬 API:
                # x = 경도, y = 위도
                latitude = float(
                    selected_place.get(
                        "latitude",
                        selected_place.get("y")
                    )
                )
                longitude = float(
                    selected_place.get(
                        "longitude",
                        selected_place.get("x")
                    )
                )

                nx, ny = latlon_to_grid(
                    latitude, longitude
                )

                # 기상청 Tool은 정각(HH:00) 지원
                # 분 단위가 있다면 해당 시간의 정각으로 조회
                weather_time = time[:2] + ":00"

                results["weather_grid"] = {
                    "nx": nx,
                    "ny": ny,
                    "requested_time": time,
                    "forecast_time": weather_time
                }

                run_tool(
                    "get_weather",
                    get_weather,
                    date=date,
                    time=weather_time,
                    location=conditions.get("place"),
                    nx=nx,
                    ny=ny
                )

            except (ValueError, TypeError) as e:
                results["get_weather"] = {
                    "ok": False,
                    "error": (
                        "장소 좌표 변환 실패: "
                        f"{type(e).__name__}"
                    )
                }


    # 3. LLM 기반 상품 검색 및 상세 가격 비교
    if "search_products" in tool_plan:
        print("[execute] 상품 검색 파이프라인 시작")

        # 날씨 조회에 성공한 경우에만 날씨 반영
        weather_result = results.get("get_weather", {})

        weather_data = None

        if weather_result.get("ok"):
            weather_data = weather_result.get("data")

        product_results = run_product_pipeline(
            llm=get_llm(),
            conditions=conditions,
            weather_data=weather_data,
            include_details=(
                "get_product_details" in tool_plan
            ),
            categories=state.get("requested_categories") or ("top", "bottom"),
            **(
                {"excluded_product_ids": state["previous_outfit_ids"]}
                if state.get("previous_outfit_ids") else {}
            ),
        )

        # 기존 Tool 결과에 상품 검색 결과 추가
        results.update(product_results)

        print("[execute] 상품 검색 파이프라인 종료")


    print("[execute] Tool 실행 종료")

    return {
        "tool_results": results,
        "execution_history": add_history(
            state, "execute"
        )
    }



# 4. 조건 평가
def evaluate_node(state: AgentState) -> dict:
    print("[evaluate] 조건 평가 단계")

    tool_results = state.get("tool_results") or {}
    evaluation = evaluate_outfit(
        state.get("conditions") or {}, tool_results,
        state.get("requested_categories") or ("top", "bottom"),
    )
    replan = plan_alternative(state, tool_results, evaluation)
    return {
        "evaluation": evaluation,
        "replan": replan,
        "execution_history": add_history(
            state, "evaluate"
        )
    }


def plan_alternative(state, tool_results, evaluation):
    plan = state.get("tool_plan") or []
    if not {"search_products", "get_product_details"}.issubset(plan):
        return {}

    blocked_code = tool_results.get("shopping_blocked_code")
    if blocked_code:
        return {"stop_reason": f"쇼핑 API 인증 또는 호출 한도 문제로 대안 탐색을 중단했습니다 ({blocked_code})."}

    selected = tool_results.get("selected_products") or {}
    checks = evaluation["checks"]
    budget = checks["budget"]
    conflicts = checks["exclusions"]["matched"]
    categories = state.get("requested_categories") or ("top", "bottom")
    missing = [
        category for category in categories
        if category not in selected or (
            len(categories) > 1 and selected[category].get("listing_only")
        )
    ]
    if conflicts:
        category = next(iter(conflicts))
    elif missing:
        category = missing[0]
    elif budget["status"] in ("not_met", "unknown"):
        items = budget["items"]
        previous_category = (state.get("replan") or {}).get("replace_category")
        category = max(categories, key=lambda item: (
            item not in items,
            budget["status"] == "unknown" and not items.get(item, {}).get("delivery_included"),
            item != previous_category,
            items.get(item, {}).get("amount", 0),
        ))
    else:
        return {}

    if state.get("replan_count", 0) >= MAX_REPLANS:
        return {
            "stop_reason": f"재계획 {MAX_REPLANS}회 안에 조건을 확인할 수 있는 코디를 찾지 못했습니다.",
        }
    return {"replace_category": category}


def replan_node(state: AgentState) -> dict:
    """기존 장소·날씨를 유지하고 대안 상품을 조회한다."""
    previous = state["tool_results"]
    category = state["replan"]["replace_category"]
    weather = previous.get("get_weather") or {}
    count = state.get("replan_count", 0) + 1
    print(f"[replan] {count}/{MAX_REPLANS}: {category}")

    product_results = run_product_pipeline(
        llm=get_llm(),
        conditions=state.get("conditions") or {},
        weather_data=weather.get("data") if weather.get("ok") else None,
        previous=previous,
        replace_category=category,
        categories=state.get("requested_categories") or ("top", "bottom"),
    )
    evaluations = list(previous.get("replanned_outfits", []))
    evaluation = state["evaluation"]
    titles = evaluation["product_titles"]
    budget = evaluation["checks"]["budget"]
    if titles and budget["status"] == "not_met":
        evaluations.append({"titles": titles, "reason": budget["reason"]})
    return {
        "tool_results": {**previous, **product_results, "replanned_outfits": evaluations},
        "replan_count": count,
        "execution_history": add_history(state, "replan"),
    }


# 5. 최종 응답
def respond_node(state: AgentState) -> dict:
    print("[respond] 최종 응답 생성")

    if is_general_chat(state):
        return {
            "final_answer": "안녕하세요. 방문 일정과 장소, 목적, 스타일, 예산을 알려주시면 날씨와 상품을 확인해 코디를 추천할 수 있습니다.",
            "execution_history": add_history(state, "respond"),
        }

    return {
        "final_answer": render_recommendation(
            state.get("tool_results") or {},
            state.get("evaluation") or {},
            (state.get("replan") or {}).get("stop_reason"),
        ),
        "execution_history": add_history(
            state, "respond"
        )
    }
