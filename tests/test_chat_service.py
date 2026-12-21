"""chat_service가 그래프 실행을 다루는 방식. RFP_DATABASE_URL이 있을 때만 실행한다.

실패하는 그래프를 테스트 안에서 만들어, mock 그래프로는 재현할 수 없는 error와 재시도를 확인한다.
endpoint로는 만들 수 없는 상황(응답을 읽지 않음, 답변 중 서버 종료)도 service를 직접 불러 확인한다.
"""

import asyncio

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from mock_graph import build_mock_graph
from langgraph.graph import END, START, StateGraph

from src.agents.state import AgentState, send_status
from src.db import crud
from src.db.database import create_engine, create_session_factory
from src.services.chat_service import AgentFailed, ChatService, ConversationBusyError, Progress

ANSWER = {"type": "answer", "content": "답변", "citations": []}


def build_failing_graph(checkpointer, failures: list[bool], error_message: str = "LLM 호출 실패"):
    """failures에 값이 남아 있는 동안 respond가 exception을 낸다."""

    async def respond(state: AgentState) -> AgentState:
        send_status("analyze")
        if failures:
            failures.pop()
            raise RuntimeError(error_message)
        return {"result": ANSWER}

    graph = StateGraph(AgentState)
    graph.add_node("respond", respond)
    graph.add_edge(START, "respond")
    graph.add_edge("respond", END)
    return graph.compile(checkpointer=checkpointer)


@pytest.fixture
def run_with_service(app_client, consultant_id, database_url):
    """work(service 만드는 함수, session_factory, consultant_id, conversation_id)를 한 event loop에서 실행한다."""

    def run_with_service(work):
        async def run():
            engine = create_engine(database_url)
            try:
                session_factory = create_session_factory(engine)
                async with session_factory() as session:
                    conversation_id = (await crud.add_conversation(session, consultant_id)).id
                    await session.commit()
                return await work(lambda graph: ChatService(session_factory, graph), consultant_id, conversation_id)
            finally:
                await engine.dispose()

        return asyncio.run(run())

    return run_with_service


async def collect(run) -> list:
    return [event async for event in run.events()]


async def saved(service, consultant_id, conversation_id) -> list[tuple[int, str, str]]:
    page = await service.list_messages(consultant_id, conversation_id, before=None, limit=100)
    return [(message.id, message.role, message.content) for message in page.messages]


def test_failed_run_sends_agent_failed_and_saves_no_answer(run_with_service):
    async def work(make_service, consultant_id, conversation_id):
        service = make_service(build_failing_graph(InMemorySaver(), [True]))
        run = await service.send_message(consultant_id, conversation_id, "평가 배점표 보여줘")
        events = await collect(run)
        page = await service.list_messages(consultant_id, conversation_id, before=None, limit=100)
        return run.question.id, events, [(m.role, m.content) for m in page.messages], page.is_answering

    question_id, events, messages, is_answering = run_with_service(work)

    assert events == [Progress("analyze"), AgentFailed()]
    # 마지막이 질문이고 답변 중이 아니면 Frontend가 재시도 button을 표시한다.
    assert messages == [("user", "평가 배점표 보여줘")]
    assert is_answering is False


def test_failure_log_names_the_error_but_not_its_message(run_with_service, caplog):
    # OpenAI의 오류 문구에는 API key의 일부가 들어 있을 수 있다.
    async def work(make_service, consultant_id, conversation_id):
        graph = build_failing_graph(InMemorySaver(), [True], "Incorrect API key provided: sk-proj-secret")
        run = await make_service(graph).send_message(consultant_id, conversation_id, "안녕")
        return await collect(run)

    with caplog.at_level("ERROR", logger="src.services.chat_service"):
        events = run_with_service(work)

    assert events[-1] == AgentFailed()
    assert "RuntimeError" in caplog.text
    # 어디서 실패했는지는 남긴다.
    assert "respond" in caplog.text
    assert "sk-proj-secret" not in caplog.text
    assert "Incorrect API key" not in caplog.text


def test_same_question_after_a_failure_reuses_the_message(run_with_service):
    async def work(make_service, consultant_id, conversation_id):
        checkpointer = InMemorySaver()
        graph = build_failing_graph(checkpointer, [True])
        service = make_service(graph)
        first = await service.send_message(consultant_id, conversation_id, "평가 배점표 보여줘")
        await collect(first)

        retry = await service.send_message(consultant_id, conversation_id, "평가 배점표 보여줘")
        events = await collect(retry)

        state = await graph.aget_state({"configurable": {"thread_id": f"c_{conversation_id}"}})
        return first.question.id, retry.question.id, events, await saved(service, consultant_id, conversation_id), state

    first_id, retry_id, events, messages, state = run_with_service(work)

    assert retry_id == first_id
    assert [type(event).__name__ for event in events] == ["Progress", "Message"]
    assert [(role, content) for _, role, content in messages] == [("user", "평가 배점표 보여줘"), ("assistant", "답변")]
    assert [message.id for message in state.values["messages"]] == [f"m_{first_id}"]


def test_different_question_after_a_failure_is_a_new_question(run_with_service):
    async def work(make_service, consultant_id, conversation_id):
        service = make_service(build_failing_graph(InMemorySaver(), [True]))
        first = await service.send_message(consultant_id, conversation_id, "평가 배점표 보여줘")
        await collect(first)

        second = await service.send_message(consultant_id, conversation_id, "클라우드 공고 있어?")
        await collect(second)
        return first.question.id, second.question.id, await saved(service, consultant_id, conversation_id)

    first_id, second_id, messages = run_with_service(work)

    assert second_id != first_id
    assert [(role, content) for _, role, content in messages] == [
        ("user", "평가 배점표 보여줘"),
        ("user", "클라우드 공고 있어?"),
        ("assistant", "답변"),
    ]


def test_answer_is_saved_even_if_nobody_reads_the_stream(run_with_service):
    async def work(make_service, consultant_id, conversation_id):
        service = make_service(build_mock_graph(InMemorySaver(), status_interval=0.01))
        await service.send_message(consultant_id, conversation_id, "질문")  # accepted만 받고 연결이 끊긴 경우
        while (await service.list_messages(consultant_id, conversation_id, before=None, limit=1)).is_answering:
            await asyncio.sleep(0.01)
        return await saved(service, consultant_id, conversation_id)

    assert [(role, content) for _, role, content in run_with_service(work)] == [
        ("user", "질문"),
        ("assistant", "예산은 3억 5천만 원입니다. [1]"),
    ]


def test_second_question_while_answering_is_busy(run_with_service):
    async def work(make_service, consultant_id, conversation_id):
        service = make_service(build_mock_graph(InMemorySaver(), status_interval=0.01))
        first = await service.send_message(consultant_id, conversation_id, "질문")
        with pytest.raises(ConversationBusyError):
            await service.send_message(consultant_id, conversation_id, "질문")
        await collect(first)
        return await saved(service, consultant_id, conversation_id)

    assert len(run_with_service(work)) == 2


def test_question_interrupted_by_shutdown_can_be_retried_after_restart(run_with_service):
    async def work(make_service, consultant_id, conversation_id):
        checkpointer = InMemorySaver()  # 재시작해도 남는 PostgreSQL의 checkpoint를 대신한다
        stopped = make_service(build_mock_graph(checkpointer, status_interval=10))
        first = await stopped.send_message(consultant_id, conversation_id, "유지보수 조건 알려줘")
        events = first.events()
        assert await anext(events) == Progress("analyze")
        await stopped.close()
        after_shutdown = await stopped.list_messages(consultant_id, conversation_id, before=None, limit=100)

        restarted = make_service(build_mock_graph(checkpointer, status_interval=0))
        retry = await restarted.send_message(consultant_id, conversation_id, "유지보수 조건 알려줘")
        await collect(retry)
        return first.question.id, retry.question.id, after_shutdown, await saved(restarted, consultant_id, conversation_id)

    first_id, retry_id, after_shutdown, messages = run_with_service(work)

    assert (after_shutdown.is_answering, len(after_shutdown.messages)) == (False, 1)
    assert retry_id == first_id
    assert [role for _, role, _ in messages] == ["user", "assistant"]


def test_clarification_that_was_not_saved_is_asked_again_on_retry(run_with_service, monkeypatch):
    # 그래프는 되물었는데 그 message를 저장하지 못한 경우. 재시도한 질문을 되묻기의 답으로 쓰면 안 된다.
    add_message = crud.add_message
    failures = [True]

    async def fail_once_for_assistant(session, conversation_id, *, role, **fields):
        if role == "assistant" and failures:
            failures.pop()
            raise RuntimeError("DB 저장 실패")
        return await add_message(session, conversation_id, role=role, **fields)

    monkeypatch.setattr(crud, "add_message", fail_once_for_assistant)

    async def work(make_service, consultant_id, conversation_id):
        service = make_service(build_mock_graph(InMemorySaver(), status_interval=0))
        first = await collect(await service.send_message(consultant_id, conversation_id, "가로등 사업 마감 언제야?"))
        retry = await collect(await service.send_message(consultant_id, conversation_id, "가로등 사업 마감 언제야?"))
        reply = await collect(await service.send_message(consultant_id, conversation_id, "R023: 스마트 가로등 통합관제"))
        return first, [getattr(e, "type", e) for e in retry], [e.type for e in reply if not isinstance(e, Progress)]

    first, retry_types, reply_types = run_with_service(work)

    assert first == [AgentFailed()]
    assert retry_types == ["clarification"]
    assert reply_types == ["answer"]
