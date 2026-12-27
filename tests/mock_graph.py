"""LLM 없이 고정 응답을 주는 그래프. chat_service와 endpoint가 그래프를 다루는 방식을 확인하는 테스트에만 쓴다.

실제 그래프(src/agents/graph.py)는 BACKLOG 7단계 전까지 되묻지 않으므로, 되묻기와 재개는 이 그래프로 확인한다.
질문 내용은 보지 않는다. CLARIFICATION_QUESTION만 되묻고, 나머지는 모두 같은 답을 준다.
"""

import asyncio
from typing import get_args

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from src.agents.state import AgentResult, AgentState, Clarification, Step, send_status

# 한꺼번에 보내면 Frontend가 진행 문구와 stream 읽기를 확인할 수 없다.
DEFAULT_STATUS_INTERVAL_SECONDS = 0.3

CLARIFICATION_QUESTION = "가로등 사업 마감 언제야?"
# docs/API.md 6번 Case 9
CLARIFICATION = Clarification(
    content="어느 공고를 말씀하시는 건가요?",
    options=["R923: 스마트 가로등 통합관제", "R931: 스마트 가로등 유지보수"],
)
# docs/API.md 6번 Case 3
ANSWER = AgentResult(
    type="answer",
    content="예산은 3억 5천만 원입니다. [1]",
    citations=[{"number": 1, "doc_id": "R923", "title": "스마트 가로등 통합관제", "page": 12, "quote": None, "client_id": None, "field": None}],
)


def route_question(state: AgentState) -> str:
    return "ask_user" if state["messages"][-1].content == CLARIFICATION_QUESTION else "respond"


async def ask_user(state: AgentState) -> AgentState:
    reply = interrupt(CLARIFICATION)
    return {"messages": [HumanMessage(reply)]}


def build_mock_graph(checkpointer: BaseCheckpointSaver, status_interval: float | None = None) -> CompiledStateGraph:
    """status_interval을 주지 않으면 DEFAULT_STATUS_INTERVAL_SECONDS를 쓴다."""

    async def respond(state: AgentState) -> AgentState:
        interval = DEFAULT_STATUS_INTERVAL_SECONDS if status_interval is None else status_interval
        for step in get_args(Step):
            send_status(step)
            await asyncio.sleep(interval)
        return {"result": ANSWER}

    graph = StateGraph(AgentState)
    graph.add_node("ask_user", ask_user)
    graph.add_node("respond", respond)
    graph.add_conditional_edges(START, route_question, ["ask_user", "respond"])
    graph.add_edge("ask_user", "respond")
    graph.add_edge("respond", END)
    return graph.compile(checkpointer=checkpointer)
