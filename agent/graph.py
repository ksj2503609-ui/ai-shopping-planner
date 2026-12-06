
from langgraph.graph import StateGraph, START, END

from agent.events import instrument_node
from agent.state import AgentState
from agent.nodes import (
    analyze_node,
    plan_node,
    execute_node,
    evaluate_node,
    replan_node,
    respond_node,
)


def after_evaluate(state: AgentState):
    return "replan" if state.get("replan", {}).get("replace_category") else "respond"


def build_graph():
    graph = StateGraph(AgentState)

    # 노드 등록
    graph.add_node("analyze", instrument_node("analyze", analyze_node))
    graph.add_node("plan", instrument_node("plan", plan_node))
    graph.add_node("execute", instrument_node("execute", execute_node))
    graph.add_node("evaluate", instrument_node("evaluate", evaluate_node))
    graph.add_node("replan", instrument_node("replan", replan_node))
    graph.add_node("respond", instrument_node("respond", respond_node))

    # 노드 연결
    graph.add_edge(START, "analyze")
    graph.add_edge("analyze", "plan")
    graph.add_edge("plan", "execute")
    graph.add_edge("execute", "evaluate")
    graph.add_conditional_edges("evaluate", after_evaluate, {"replan": "replan", "respond": "respond"})
    graph.add_edge("replan", "evaluate")
    graph.add_edge("respond", END)

    # 실행 가능한 그래프로 컴파일
    return graph.compile()


app = build_graph()
