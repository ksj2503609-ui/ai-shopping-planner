"""세션별 직전 대화 요약으로 LangGraph를 실행한다."""

from copy import deepcopy
from threading import Lock
from uuid import uuid4

from langgraph.store.memory import InMemoryStore

from agent.graph import app
from agent.logging_agent import LoggingAgent


def _turn_summary(result):
    products = {}
    selected = result.get("tool_results", {}).get("selected_products", {})
    for category, item in selected.items():
        product = item.get("product") or {}
        product_id = product.get("product_id")
        products[category] = {
            "product_id": str(product_id) if product_id is not None else None,
            "title": product.get("title"),
        }
    return {
        "user_input": result["user_input"],
        "conditions": deepcopy(result["conditions"]),
        "answer": result["final_answer"],
        "products": products,
        "requested_categories": result.get("requested_categories", ["top", "bottom"]),
    }


_store = InMemoryStore()
_locks = tuple(Lock() for _ in range(32))
_logging_agent = LoggingAgent()


def _plan_source(result):
    conflicts = result.get("evaluation", {}).get("checks", {}).get("exclusions", {}).get("matched", {})
    selected = {}
    for category, item in result.get("tool_results", {}).get("selected_products", {}).items():
        product = item.get("product") or {}
        if category in conflicts or not product.get("title"):
            continue
        detail = item.get("detail") or {}
        store = detail.get("cheapest_store") or {}
        selected[category] = {
            "product": {key: product.get(key) for key in ("title", "product_id", "product_url")},
            "detail": {
                "comparison_basis": detail.get("comparison_basis"),
                "cheapest_store": {key: store.get(key) for key in ("seller", "price", "total", "url")},
            },
        }
    return {
        "run_id": result["run_id"],
        "conditions": deepcopy(result["conditions"]),
        "final_answer": result["final_answer"],
        "tool_results": {"selected_products": selected},
    }


def get_plan_source(session_id: str, run_id: str):
    """지정한 실행이 세션의 최신 결과이면 저장용 요약을 반환한다."""
    item = _store.get(("conversation", session_id), "latest_plan")
    if item is None or item.value["run_id"] != run_id:
        return None
    return deepcopy(item.value)


def invoke_session(session_id: str, user_input: str):
    """직전 대화를 적용하고 성공한 실행의 요약을 같은 세션에 저장한다."""
    if not isinstance(session_id, str) or not session_id.strip():
        raise ValueError("session_id를 입력하세요.")

    namespace = ("conversation", session_id)
    # 같은 세션의 읽기, 실행, 저장 순서를 보장한다.
    with _locks[hash(session_id) % len(_locks)]:
        previous = _store.get(namespace, "latest")
        run_id = uuid4().hex
        state = {
            "user_input": user_input, "session_id": session_id,
            "run_id": run_id, "replan_count": 0,
        }
        if previous is not None:
            state["previous_turn"] = deepcopy(previous.value)

        with _logging_agent.capture(run_id):
            result = app.invoke(state)
        _store.put(namespace, "latest", _turn_summary(result))
        _store.put(namespace, "latest_plan", _plan_source(result))
    return result
