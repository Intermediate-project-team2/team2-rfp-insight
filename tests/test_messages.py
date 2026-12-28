"""message 전송(docs/BACKLOG.md 3단계 TC-MSG). RFP_DATABASE_URL이 있을 때만 실행한다.

mock 그래프(tests/mock_graph.py)는 "가로등 사업 마감 언제야?"만 되묻고 나머지는 같은 답을 준다.
실제 그래프의 답변, 실패, 재시도는 tests/test_agent_messages.py에서 확인한다.
"""

import re
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import text


QUESTION = "스마트 가로등 사업 예산 얼마야?"
CLARIFICATION_QUESTION = "가로등 사업 마감 언제야?"
OPTIONS = ["R923: 스마트 가로등 통합관제", "R931: 스마트 가로등 유지보수"]
STATUSES = [
    {"step": "analyze", "message": "질문을 분석하는 중입니다"},
    {"step": "find", "message": "공고를 찾는 중입니다"},
    {"step": "client", "message": "고객사 정보를 확인하는 중입니다"},
    {"step": "search", "message": "공고 본문을 검색하는 중입니다"},
    {"step": "calculate", "message": "계산하는 중입니다"},
    {"step": "answer", "message": "답변을 작성하는 중입니다"},
    {"step": "verify", "message": "출처를 확인하는 중입니다"},
]
KST_TIME = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+09:00"
LOGIN_EMAIL, LOGIN_PASSWORD = "consultant1@example.com", "demo-password"
LOGIN_BODY = {"email": LOGIN_EMAIL, "password": LOGIN_PASSWORD}
OTHER_LOGIN = {"email": "consultant2@example.com", "password": "other-password"}


def message_count(database_url: str) -> int:
    engine = create_sync_engine(database_url)
    try:
        with engine.connect() as connection:
            return connection.execute(text("SELECT count(*) FROM messages")).scalar_one()
    finally:
        engine.dispose()


def history(client: TestClient, conversation_id: str) -> dict:
    response = client.get(f"/api/conversations/{conversation_id}/messages")
    assert response.status_code == 200
    return response.json()


def test_question_is_saved_and_answered_over_the_stream(logged_in_client, new_conversation, ask):
    conversation_id = new_conversation(logged_in_client)

    events = ask(logged_in_client, conversation_id, QUESTION)

    assert [event for event, _ in events] == ["accepted", *["status"] * len(STATUSES), "result"]
    accepted, result = events[0][1], events[-1][1]
    assert re.fullmatch(KST_TIME, accepted.pop("created_at"))
    assert accepted == {
        "message_id": "m_1",
        "role": "user",
        "type": None,
        "content": QUESTION,
        "citations": [],
        "options": [],
    }
    assert [data for _, data in events[1:-1]] == STATUSES
    assert re.fullmatch(KST_TIME, result.pop("created_at"))
    assert result == {
        "message_id": "m_2",
        "role": "assistant",
        "type": "answer",
        "content": "예산은 3억 5천만 원입니다. [1]",
        "citations": [{"number": 1, "doc_id": "R923", "title": "스마트 가로등 통합관제", "page": 12, "quote": None, "client_id": None, "field": None}],
        "options": [],
    }


def test_history_shows_question_then_answer(logged_in_client, new_conversation, ask):
    conversation_id = new_conversation(logged_in_client)
    events = ask(logged_in_client, conversation_id, QUESTION)

    assert history(logged_in_client, conversation_id) == {
        "messages": [events[0][1], events[-1][1]],
        "has_more": False,
        "is_answering": False,
    }


def test_same_question_after_an_answer_is_a_new_question(logged_in_client, new_conversation, ask):
    conversation_id = new_conversation(logged_in_client)
    ask(logged_in_client, conversation_id, QUESTION)

    events = ask(logged_in_client, conversation_id, QUESTION)

    assert (events[0][1]["message_id"], events[-1][1]["message_id"]) == ("m_3", "m_4")


def test_clarification_is_answered_with_an_option(logged_in_client, new_conversation, ask):
    conversation_id = new_conversation(logged_in_client)

    first = ask(logged_in_client, conversation_id, CLARIFICATION_QUESTION)

    assert [event for event, _ in first] == ["accepted", "result"]
    clarification = first[-1][1]
    assert (clarification["type"], clarification["content"]) == ("clarification", "어느 공고를 말씀하시는 건가요?")
    assert (clarification["options"], clarification["citations"]) == (OPTIONS, [])

    second = ask(logged_in_client, conversation_id, OPTIONS[0])

    assert [event for event, _ in second] == ["accepted", *["status"] * len(STATUSES), "result"]
    assert (second[0][1]["role"], second[0][1]["content"]) == ("user", OPTIONS[0])
    assert second[-1][1]["type"] == "answer"
    saved = history(logged_in_client, conversation_id)["messages"]
    assert [(m["role"], m["type"]) for m in saved] == [
        ("user", None),
        ("assistant", "clarification"),
        ("user", None),
        ("assistant", "answer"),
    ]


def test_another_question_is_taken_as_the_reply_to_the_clarification(logged_in_client, new_conversation, ask):
    conversation_id = new_conversation(logged_in_client)
    ask(logged_in_client, conversation_id, CLARIFICATION_QUESTION)

    # 새 질문으로 처리했다면 이 질문도 다시 되물었을 것이다.
    events = ask(logged_in_client, conversation_id, CLARIFICATION_QUESTION)

    assert [event for event, _ in events].count("result") == 1
    assert events[-1][1]["type"] == "answer"


def test_clarification_can_be_answered_after_the_server_restarts(
    database_url, register, new_conversation, ask, mock_app_factory,
):
    with TestClient(mock_app_factory()) as client:
        register(LOGIN_EMAIL, "김입찰", LOGIN_PASSWORD)
        assert client.post("/api/auth/login", json=LOGIN_BODY).status_code == 200
        conversation_id = new_conversation(client)
        assert ask(client, conversation_id, CLARIFICATION_QUESTION)[-1][1]["type"] == "clarification"

    with TestClient(mock_app_factory()) as client:
        assert client.post("/api/auth/login", json=LOGIN_BODY).status_code == 200
        events = ask(client, conversation_id, OPTIONS[0])

    assert [event for event, _ in events] == ["accepted", *["status"] * len(STATUSES), "result"]
    assert events[-1][1]["type"] == "answer"


def test_new_question_is_rejected_while_answering(logged_in_client, new_conversation, ask, wait_until, slow_answers):
    conversation_id = new_conversation(logged_in_client)
    other_conversation = new_conversation(logged_in_client)

    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(ask, logged_in_client, conversation_id, QUESTION)
        wait_until(lambda: history(logged_in_client, conversation_id)["is_answering"])

        busy = logged_in_client.post(f"/api/conversations/{conversation_id}/messages", json={"content": "다른 질문"})
        elsewhere = logged_in_client.post(f"/api/conversations/{other_conversation}/messages", json={"content": "질문"})
        events = first.result(timeout=10)

    assert busy.status_code == 409
    assert busy.json() == {
        "code": "CONVERSATION_BUSY",
        "message": "앞 질문에 답변하는 중입니다. 답변이 끝난 뒤 다시 보내 주세요.",
    }
    # 다른 conversation은 막지 않는다.
    assert elsewhere.status_code == 200
    assert events[-1][0] == "result"
    # 거절한 질문은 저장하지 않고, 답변이 끝나면 다시 질문할 수 있다.
    assert [m["content"] for m in history(logged_in_client, conversation_id)["messages"]][0::2] == [QUESTION]
    assert ask(logged_in_client, conversation_id, "다른 질문")[-1][0] == "result"


def test_question_without_login_is_rejected(app_client):
    response = app_client.post("/api/conversations/c_1/messages", json={"content": QUESTION})

    assert response.status_code == 401
    assert response.json()["code"] == "NOT_AUTHENTICATED"


@pytest.mark.parametrize("conversation_id", ["c_999", "c_0", "7", "abc", "m_1", "c_99999999999999999999"])
def test_question_to_missing_conversation_is_not_found(logged_in_client, database_url, conversation_id):
    response = logged_in_client.post(f"/api/conversations/{conversation_id}/messages", json={"content": QUESTION})

    assert response.status_code == 404
    assert response.json() == {"code": "NOT_FOUND", "message": "대화를 찾을 수 없습니다."}
    assert message_count(database_url) == 0


def test_question_to_another_consultants_conversation_is_not_found(
    logged_in_client, register, new_conversation, database_url
):
    register(OTHER_LOGIN["email"], "박제안", OTHER_LOGIN["password"])
    assert logged_in_client.post("/api/auth/login", json=OTHER_LOGIN).status_code == 200
    others_conversation = new_conversation(logged_in_client)
    assert logged_in_client.post("/api/auth/login", json=LOGIN_BODY).status_code == 200

    response = logged_in_client.post(f"/api/conversations/{others_conversation}/messages", json={"content": QUESTION})

    assert response.status_code == 404
    assert response.json() == {"code": "NOT_FOUND", "message": "대화를 찾을 수 없습니다."}
    assert message_count(database_url) == 0


@pytest.mark.parametrize("body", [{"content": ""}, {"content": "  \n\t "}, {}, {"content": None}])
def test_empty_question_is_rejected(logged_in_client, new_conversation, database_url, body):
    conversation_id = new_conversation(logged_in_client)

    response = logged_in_client.post(f"/api/conversations/{conversation_id}/messages", json=body)

    assert response.status_code == 422
    assert response.json() == {"code": "INVALID_INPUT", "message": "질문을 입력해 주세요."}
    assert message_count(database_url) == 0


def test_question_longer_than_the_limit_is_rejected(logged_in_client, new_conversation, ask, database_url):
    conversation_id = new_conversation(logged_in_client)

    too_long = logged_in_client.post(f"/api/conversations/{conversation_id}/messages", json={"content": "가" * 4001})

    assert too_long.status_code == 422
    assert too_long.json() == {"code": "INVALID_INPUT", "message": "질문은 4,000자까지 보낼 수 있습니다."}
    assert message_count(database_url) == 0

    events = ask(logged_in_client, conversation_id, "가" * 4000)

    assert events[0][1]["content"] == "가" * 4000
    assert events[-1][0] == "result"


def test_question_limit_follows_the_setting(database_url, register, new_conversation, ask, monkeypatch, mock_app_factory):
    monkeypatch.setenv("RFP_MAX_QUESTION_LENGTH", "10")
    with TestClient(mock_app_factory()) as client:
        register(LOGIN_EMAIL, "김입찰", LOGIN_PASSWORD)
        assert client.post("/api/auth/login", json=LOGIN_BODY).status_code == 200
        conversation_id = new_conversation(client)

        too_long = client.post(f"/api/conversations/{conversation_id}/messages", json={"content": "가" * 11})
        events = ask(client, conversation_id, "가" * 10)

    assert too_long.json() == {"code": "INVALID_INPUT", "message": "질문은 10자까지 보낼 수 있습니다."}
    assert events[-1][0] == "result"
