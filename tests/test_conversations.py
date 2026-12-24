"""conversation 생성(docs/BACKLOG.md 2단계 TC-AUTH-05)과 목록 조회(10단계 TC-LIST).

RFP_DATABASE_URL이 있을 때만 실행한다.
"""

import re
from datetime import datetime, timedelta

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import text

from src.db import crud
from src.services.chat_service import ChatService


def test_each_request_creates_a_new_conversation_of_the_consultant(logged_in_client, consultant_id, database_url):
    first = logged_in_client.post("/api/conversations")
    second = logged_in_client.post("/api/conversations")

    assert first.status_code == second.status_code == 201
    ids = [first.json()["conversation_id"], second.json()["conversation_id"]]
    assert all(re.fullmatch(r"c_[1-9][0-9]*", value) for value in ids)
    assert ids[0] != ids[1]

    engine = create_sync_engine(database_url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(text("SELECT id, consultant_id FROM conversations ORDER BY id")).all()
    finally:
        engine.dispose()
    assert [(f"c_{row.id}", row.consultant_id) for row in rows] == [(ids[0], consultant_id), (ids[1], consultant_id)]


@pytest.fixture
def save_conversation(with_sessions):
    """질문을 차례로 저장한 conversation을 만들고 id를 돌려주는 함수. 질문이 없으면 빈 conversation이다."""

    def save_conversation(consultant_id: int, *questions: str) -> int:
        async def work(session_factory):
            async with session_factory() as session:
                conversation = await crud.add_conversation(session, consultant_id)
                for question in questions:
                    await crud.add_message(session, conversation.id, role="user", content=question)
                await session.commit()
                return conversation.id

        return with_sessions(work)

    return save_conversation


@pytest.fixture
def save_answer(with_sessions):
    """conversation에 답변을 저장하고 저장된 message를 돌려주는 함수."""

    def save_answer(conversation_id: int, content: str):
        async def work(session_factory):
            async with session_factory() as session:
                answer = await crud.add_message(
                    session, conversation_id, role="assistant", type="answer", content=content
                )
                await session.commit()
                return answer

        return with_sessions(work)

    return save_answer


@pytest.fixture
def list_conversations(with_sessions):
    """service로 조회한 목록을 돌려주는 함수."""

    def list_conversations(consultant_id: int):
        return with_sessions(lambda factory: ChatService(factory, graph=None).list_conversations(consultant_id))

    return list_conversations


def test_list_is_empty_without_conversations(consultant_id, list_conversations):
    assert list_conversations(consultant_id) == []


def test_list_excludes_conversations_without_messages(consultant_id, save_conversation, list_conversations):
    asked = save_conversation(consultant_id, "예산 얼마야?")
    save_conversation(consultant_id)

    assert [c.id for c in list_conversations(consultant_id)] == [asked]


def test_list_excludes_conversations_of_other_consultants(
    consultant_id, register, save_conversation, list_conversations
):
    other = register("consultant2@example.com", "박제안", "demo-password")
    mine = save_conversation(consultant_id, "내 질문")
    save_conversation(other, "다른 사람의 질문")

    assert [c.id for c in list_conversations(consultant_id)] == [mine]


def test_list_is_ordered_by_last_message(consultant_id, save_conversation, save_answer, list_conversations):
    first = save_conversation(consultant_id, "첫 대화")
    second = save_conversation(consultant_id, "둘째 대화")
    third = save_conversation(consultant_id, "셋째 대화")
    save_answer(first, "늦게 도착한 답변")

    assert [c.id for c in list_conversations(consultant_id)] == [first, third, second]


def test_title_is_the_whole_first_question(consultant_id, save_conversation, save_answer, list_conversations):
    question = "\n\n아래 공고의  예산을 알려줘\n" + "스마트 가로등 통합관제 " * 5
    conversation_id = save_conversation(consultant_id, question, "둘째 질문")
    save_answer(conversation_id, "답변")

    assert [c.title for c in list_conversations(consultant_id)] == [question]


def test_updated_at_is_the_time_of_the_last_message(consultant_id, save_conversation, save_answer, list_conversations):
    conversation_id = save_conversation(consultant_id, "예산 얼마야?")
    answer = save_answer(conversation_id, "3억 5천만 원")

    assert [c.updated_at for c in list_conversations(consultant_id)] == [answer.created_at]


def test_list_returns_the_latest_50(consultant_id, save_conversation, list_conversations):
    ids = [save_conversation(consultant_id, f"질문 {number}") for number in range(51)]

    assert [c.id for c in list_conversations(consultant_id)] == ids[:0:-1]


def test_endpoint_lists_answered_and_unanswered_conversations(
    logged_in_client, consultant_id, new_conversation, ask, save_conversation
):
    answered = new_conversation(logged_in_client)
    ask(logged_in_client, answered, "스마트 가로등 사업 예산 얼마야?")
    unanswered = save_conversation(consultant_id, "답변에 실패한 질문")

    response = logged_in_client.get("/api/conversations")

    assert response.status_code == 200
    assert [(c["conversation_id"], c["title"]) for c in response.json()["conversations"]] == [
        (f"c_{unanswered}", "답변에 실패한 질문"),
        (answered, "스마트 가로등 사업 예산 얼마야?"),
    ]


def test_endpoint_returns_an_empty_list_without_conversations(logged_in_client):
    response = logged_in_client.get("/api/conversations")

    assert (response.status_code, response.json()) == (200, {"conversations": []})


def test_endpoint_returns_updated_at_in_kst_seconds(
    logged_in_client, consultant_id, save_conversation, save_answer
):
    answer = save_answer(save_conversation(consultant_id, "예산 얼마야?"), "3억 5천만 원")

    updated_at = logged_in_client.get("/api/conversations").json()["conversations"][0]["updated_at"]

    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+09:00", updated_at)
    assert timedelta(0) <= answer.created_at - datetime.fromisoformat(updated_at) < timedelta(seconds=1)
