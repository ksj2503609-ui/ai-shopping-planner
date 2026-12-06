"""Agent 실행 이벤트를 메인 흐름과 독립적으로 구독할 수 있게 한다."""

from contextvars import ContextVar
from copy import deepcopy
from datetime import UTC, datetime
from threading import Lock
from time import perf_counter
from uuid import uuid4


_context = ContextVar("agent_event_context", default=None)
_subscribers = {}
_lock = Lock()


def subscribe(callback):
    """이벤트 콜백을 등록하고 구독 해제 함수를 반환한다."""
    subscription = uuid4().hex
    with _lock:
        _subscribers[subscription] = callback

    def unsubscribe():
        with _lock:
            _subscribers.pop(subscription, None)

    return unsubscribe


def publish(event_type, **payload):
    context = _context.get()
    if context is None:
        return
    with _lock:
        subscribers = tuple(_subscribers.values())
    if not subscribers:
        return
    event = {
        "type": event_type,
        "timestamp": datetime.now(UTC).isoformat(),
        **context,
        **payload,
    }
    for subscriber in subscribers:
        try:
            subscriber(deepcopy(event))
        except Exception:
            # 구독자의 실패가 메인 Agent 결과를 바꾸지 않는다.
            continue


def instrument_node(name, node):
    def wrapped(state):
        run_id = state.get("run_id") or uuid4().hex
        token = _context.set({
            "run_id": run_id,
            "session_id": state.get("session_id"),
            "stage": name,
        })
        publish("stage.started")
        started = perf_counter()
        try:
            result = node(state)
        except Exception as exc:
            publish("stage.finished", ok=False, error_code=type(exc).__name__,
                    duration_ms=round((perf_counter() - started) * 1000, 3))
            raise
        else:
            publish("stage.finished", ok=True, duration_ms=round((perf_counter() - started) * 1000, 3))
            return {**result, "run_id": run_id}
        finally:
            _context.reset(token)

    return wrapped


def call_tool(name, tool, **inputs):
    if _context.get() is None:
        return tool(**inputs)
    call_id = uuid4().hex
    publish("tool.requested", tool=name, call_id=call_id, inputs=inputs)
    started = perf_counter()
    try:
        response = tool(**inputs)
    except Exception as exc:
        publish("tool.responded", tool=name, call_id=call_id, ok=False,
                error_code=type(exc).__name__, duration_ms=round((perf_counter() - started) * 1000, 3))
        raise
    result = response if isinstance(response, dict) else {}
    ok = result.get("ok") is True
    error = result.get("error")
    error_code = None
    if not ok:
        error_code = error.get("code") if isinstance(error, dict) else None
        error_code = error_code or ("TOOL_FAILURE" if result else "INVALID_RESPONSE")
    data = result.get("data")
    summary = {}
    if isinstance(data, dict):
        for field in ("places", "products", "stores"):
            if isinstance(data.get(field), list):
                summary[f"{field}_count"] = len(data[field])
        for field in ("comparison_possible", "temperature_c", "precipitation_probability_pct"):
            if isinstance(data.get(field), (int, float)):
                summary[field] = data[field]
    publish(
        "tool.responded", tool=name, call_id=call_id,
        ok=ok, error_code=error_code,
        duration_ms=round((perf_counter() - started) * 1000, 3),
        summary=summary,
    )
    return response
