"""실제 그래프(BACKLOG 5단계). node를 연결하고 다음 node를 정한다.

지금은 agent ⇄ tools → answer다. 답변은 agent가 쓰고, answer는 그 답변의 출처를 검사한다. grade, rewrite, verify, abstain은 6단계, ask_user는 7단계에 추가한다.
chat_service와 주고받는 형식은 state.py에 있다.
"""

from collections.abc import Callable
from datetime import date

from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from src.agents.nodes import is_answer, kst_today, make_agent, make_answer, make_tools
from src.agents.state import AgentState


def route_after_agent(state: AgentState) -> str:
    """agent가 답변 하나만 냈으면 answer로 간다. 답변을 다른 도구와 함께 냈으면 tools가 답변을 받지 않고 돌려보낸다."""
    return "answer" if is_answer(state["messages"][-1]) else "tools"


def build_graph(
    checkpointer: BaseCheckpointSaver,
    llm: BaseChatModel,
    tools: list[BaseTool],
    today: Callable[[], date] = kst_today,
) -> CompiledStateGraph:
    """today는 지시문에 넣을 오늘 날짜를 주는 함수다. 테스트에서 날짜를 고정할 때만 바꾼다."""
    graph = StateGraph(AgentState)
    graph.add_node("agent", make_agent(llm, tools, today))
    graph.add_node("tools", make_tools(tools))
    graph.add_node("answer", make_answer(llm, today))
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", route_after_agent, ["tools", "answer"])
    graph.add_edge("tools", "agent")
    graph.add_edge("answer", END)
    return graph.compile(checkpointer=checkpointer)
