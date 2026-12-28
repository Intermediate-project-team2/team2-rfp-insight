"""messages 테이블의 저장과 조회(src/db/crud.py). RFP_DATABASE_URL이 있을 때만 실행한다."""

import asyncio

import pytest
from sqlalchemy.exc import IntegrityError

from src.db import crud
from src.db.database import create_engine, create_session_factory


def run_in_session(database_url: str, work):
    """work(session)을 실행하고 commit한 뒤 결과를 돌려준다."""

    async def run():
        engine = create_engine(database_url)
        try:
            async with create_session_factory(engine)() as session:
                result = await work(session)
                await session.commit()
                return result
        finally:
            await engine.dispose()

    return asyncio.run(run())


@pytest.fixture
def conversation_id(consultant_id, database_url) -> int:
    async def work(session):
        return (await crud.add_conversation(session, consultant_id)).id

    return run_in_session(database_url, work)


def test_get_conversation_returns_only_the_consultants_own(conversation_id, consultant_id, register, database_url):
    other = register("consultant2@example.com", "박제안", "demo-password")

    async def work(session):
        mine = await crud.get_conversation(session, conversation_id, consultant_id)
        others = await crud.get_conversation(session, conversation_id, other)
        missing = await crud.get_conversation(session, conversation_id + 1, consultant_id)
        return mine.id, others, missing

    assert run_in_session(database_url, work) == (conversation_id, None, None)


def test_user_message_is_saved_with_defaults(conversation_id, database_url):
    async def work(session):
        message = await crud.add_message(session, conversation_id, role="user", content="예산 얼마야?")
        return message.id, message.role, message.type, message.citations, message.options, message.created_at.tzinfo

    message_id, role, type_, citations, options, tzinfo = run_in_session(database_url, work)
    assert (message_id, role, type_, citations, options) == (1, "user", None, [], [])
    assert tzinfo is not None


def test_assistant_message_keeps_citations_and_options(conversation_id, database_url):
    citation = {"number": 1, "doc_id": "R923", "title": "스마트 가로등 통합관제", "page": 12, "quote": None, "client_id": None, "field": None}

    async def work(session):
        answer = await crud.add_message(
            session, conversation_id, role="assistant", type="answer", content="3억 5천만 원 [1]", citations=[citation]
        )
        question = await crud.add_message(
            session, conversation_id, role="assistant", type="clarification", content="어느 공고?", options=["A", "B"]
        )
        return answer.id, question.id

    answer_id, question_id = run_in_session(database_url, work)

    async def read(session):
        answer = await crud.get_message(session, conversation_id, answer_id)
        question = await crud.get_message(session, conversation_id, question_id)
        return answer.citations, question.options, question.type

    assert run_in_session(database_url, read) == ([citation], ["A", "B"], "clarification")


@pytest.mark.parametrize(
    "fields",
    [
        {"role": "user", "type": "answer"},  # user message에는 type이 없다
        {"role": "assistant", "type": None},  # assistant message에는 type이 있다
        {"role": "system", "type": None},
        {"role": "assistant", "type": "error"},
    ],
)
def test_role_and_type_that_break_the_rule_are_rejected(conversation_id, database_url, fields):
    async def work(session):
        await crud.add_message(session, conversation_id, content="x", **fields)

    with pytest.raises(IntegrityError):
        run_in_session(database_url, work)


def test_last_message_is_the_newest_of_the_conversation(conversation_id, consultant_id, database_url):
    async def work(session):
        other = await crud.add_conversation(session, consultant_id)
        empty = await crud.get_last_message(session, conversation_id)
        await crud.add_message(session, conversation_id, role="user", content="첫 질문")
        second = await crud.add_message(session, conversation_id, role="user", content="둘째 질문")
        await crud.add_message(session, other.id, role="user", content="다른 대화")
        last = await crud.get_last_message(session, conversation_id)
        return empty, last.id == second.id, last.content

    assert run_in_session(database_url, work) == (None, True, "둘째 질문")


def test_get_message_does_not_return_a_message_of_another_conversation(conversation_id, consultant_id, database_url):
    async def work(session):
        other = await crud.add_conversation(session, consultant_id)
        message = await crud.add_message(session, other.id, role="user", content="다른 대화")
        return await crud.get_message(session, conversation_id, message.id)

    assert run_in_session(database_url, work) is None


def test_list_messages_returns_newest_first_before_the_cursor(conversation_id, consultant_id, database_url):
    async def work(session):
        other = await crud.add_conversation(session, consultant_id)
        ids = []
        for number in range(1, 5):
            ids.append((await crud.add_message(session, conversation_id, role="user", content=f"질문 {number}")).id)
            await crud.add_message(session, other.id, role="user", content="다른 대화")
        newest = await crud.list_messages(session, conversation_id, before=None, limit=3)
        older = await crud.list_messages(session, conversation_id, before=ids[2], limit=3)
        return ids, [m.id for m in newest], [m.id for m in older]

    ids, newest, older = run_in_session(database_url, work)
    assert newest == [ids[3], ids[2], ids[1]]
    assert older == [ids[1], ids[0]]


def test_deleting_a_conversation_deletes_its_messages(conversation_id, database_url):
    from sqlalchemy import text

    async def work(session):
        await crud.add_message(session, conversation_id, role="user", content="질문")
        await session.flush()
        await session.execute(text("DELETE FROM conversations WHERE id = :id"), {"id": conversation_id})
        return await session.scalar(text("SELECT count(*) FROM messages"))

    assert run_in_session(database_url, work) == 0
