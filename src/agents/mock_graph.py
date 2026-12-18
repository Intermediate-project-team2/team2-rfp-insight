"""LLM 없이 고정 응답을 주는 그래프(BACKLOG 3단계). 5단계에서 실제 그래프로 바꾸고 이 파일을 지운다.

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
    options=["R023: 스마트 가로등 통합관제", "R031: 스마트 가로등 유지보수"],
)
# docs/API.md 6번 Case 3
ANSWER = AgentResult(
    type="answer",
    content="예산은 3억 5천만 원입니다. [1]",
    citations=[{"number": 1, "doc_id": "R023", "title": "스마트 가로등 통합관제", "page": 12, "quote": None}],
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
