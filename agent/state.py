
from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    # 사용자 요청
    user_input: str
    session_id: str
    run_id: str

    # 사용자 조건
    conditions: dict[str, Any]
    requested_categories: list[str]
    previous_turn: dict[str, Any]
    previous_outfit_ids: dict[str, list[str]]

    # Tool 실행 계획
    tool_plan: list[str]
    # Tool 선택 이유
    tool_plan_reason: str   

    # Tool 실행 결과
    tool_results: dict[str, Any]

    # 조건 평가 결과
    evaluation: dict[str, Any]

    # 재계획 횟수
    replan_count: int
    replan: dict[str, Any]

    # 최종 답변
    final_answer: str

    # 실행된 노드 기록 (임시 테스트용)
    execution_history: list[str]
