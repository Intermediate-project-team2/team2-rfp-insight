"""3단계 mock 그래프. 메모리 checkpointer로 그래프만 실행하므로 DB가 필요 없다."""

import asyncio

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from src.agents.mock_graph import build_mock_graph

ALL_STEPS = ["analyze", "find", "summary", "search", "calculate", "answer", "verify"]
CLARIFICATION_QUESTION = "가로등 사업 마감 언제야?"


def question(content: str, message_id: str) -> dict:
    return {"messages": [HumanMessage(content, id=message_id)], "result": None}


def run(graph, thread_id: str, graph_input):
    """그래프를 끝까지 실행하고 (보낸 step 목록, 마지막 state)를 돌려준다."""

    async def work():
        config = {"configurable": {"thread_id": thread_id}}
        steps = [chunk["step"] async for chunk in graph.astream(graph_input, config, stream_mode="custom")]
        return steps, await graph.aget_state(config)

    return asyncio.run(work())


def test_question_gets_the_fixed_answer_after_every_step():
    graph = build_mock_graph(InMemorySaver(), status_interval=0)

    steps, state = run(graph, "c_1", question("스마트 가로등 사업 예산 얼마야?", "m_1"))

    assert steps == ALL_STEPS
    assert state.next == () and state.interrupts == ()
    assert state.values["result"] == {
        "type": "answer",
        "content": "예산은 3억 5천만 원입니다. [1]",
        "citations": [{"number": 1, "doc_id": "R023", "title": "스마트 가로등 통합관제", "page": 12, "quote": None}],
    }


def test_answer_does_not_depend_on_the_question():
    graph = build_mock_graph(InMemorySaver(), status_interval=0)

    _, first = run(graph, "c_1", question("스마트 가로등 사업 예산 얼마야?", "m_1"))
    _, second = run(graph, "c_1", question("클라우드 공고 있어?", "m_3"))

    assert second.values["result"] == first.values["result"]
    assert [message.id for message in second.values["messages"]] == ["m_1", "m_3"]


def test_clarification_question_stops_and_asks_which_notice():
    graph = build_mock_graph(InMemorySaver(), status_interval=0)

    steps, state = run(graph, "c_1", question(CLARIFICATION_QUESTION, "m_1"))

    assert steps == []
    assert state.values["result"] is None
    assert [interrupt.value for interrupt in state.interrupts] == [
        {
            "content": "어느 공고를 말씀하시는 건가요?",
            "options": ["R023: 스마트 가로등 통합관제", "R031: 스마트 가로등 유지보수"],
        }
    ]


def test_any_reply_to_the_clarification_continues_to_the_answer():
    for reply in ["R023: 스마트 가로등 통합관제", "클라우드 공고 있어?", CLARIFICATION_QUESTION]:
        graph = build_mock_graph(InMemorySaver(), status_interval=0)
        run(graph, "c_1", question(CLARIFICATION_QUESTION, "m_1"))

        steps, state = run(graph, "c_1", Command(resume=reply))

        assert steps == ALL_STEPS
        assert state.next == () and state.interrupts == ()
        assert state.values["result"]["type"] == "answer"
        assert state.values["messages"][-1].content == reply


def test_status_interval_delays_each_step():
    graph = build_mock_graph(InMemorySaver(), status_interval=0.02)

    async def work():
        loop = asyncio.get_running_loop()
        started = loop.time()
        async for _ in graph.astream(question("질문", "m_1"), {"configurable": {"thread_id": "c_1"}}):
            pass
        return loop.time() - started

    assert asyncio.run(work()) >= 0.02 * len(ALL_STEPS)
