"""지난 message 조회(docs/BACKLOG.md 3단계 TC-HIS). RFP_DATABASE_URL이 있을 때만 실행한다."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

LOGIN = {"email": "consultant1@example.com", "password": "demo-password"}
OTHER_LOGIN = {"email": "consultant2@example.com", "password": "other-password"}


def get_messages(client: TestClient, conversation_id: str, **params) -> dict:
    response = client.get(f"/api/conversations/{conversation_id}/messages", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def ids(page: dict) -> list[str]:
    return [message["message_id"] for message in page["messages"]]


@pytest.fixture
def conversation_with_four_messages(logged_in_client, new_conversation, ask) -> str:
    conversation_id = new_conversation(logged_in_client)
    ask(logged_in_client, conversation_id, "스마트 가로등 사업 예산 얼마야?")
    ask(logged_in_client, conversation_id, "그 사업 보안 요구사항 정리해줘")
    return conversation_id


def test_new_conversation_has_no_message(logged_in_client, new_conversation):
    conversation_id = new_conversation(logged_in_client)

    assert get_messages(logged_in_client, conversation_id) == {"messages": [], "has_more": False, "is_answering": False}


def test_latest_page_is_in_old_to_new_order(logged_in_client, conversation_with_four_messages):
    page = get_messages(logged_in_client, conversation_with_four_messages, limit=2)

    assert ids(page) == ["m_3", "m_4"]
    assert [m["role"] for m in page["messages"]] == ["user", "assistant"]
    assert (page["has_more"], page["is_answering"]) == (True, False)


def test_before_returns_the_older_page(logged_in_client, conversation_with_four_messages):
    page = get_messages(logged_in_client, conversation_with_four_messages, limit=2, before="m_3")

    assert ids(page) == ["m_1", "m_2"]
    assert page["has_more"] is False


def test_page_does_not_include_messages_of_other_conversations(logged_in_client, new_conversation, ask):
    first = new_conversation(logged_in_client)
    second = new_conversation(logged_in_client)
    ask(logged_in_client, first, "첫 대화 질문")
    ask(logged_in_client, second, "둘째 대화 질문")
    ask(logged_in_client, first, "첫 대화 둘째 질문")

    assert ids(get_messages(logged_in_client, first)) == ["m_1", "m_2", "m_5", "m_6"]
    assert ids(get_messages(logged_in_client, first, before="m_5", limit=1)) == ["m_2"]


def test_default_page_size_is_20(logged_in_client, new_conversation, ask):
    conversation_id = new_conversation(logged_in_client)
    for number in range(11):
        ask(logged_in_client, conversation_id, f"질문 {number}")

    page = get_messages(logged_in_client, conversation_id)

    assert ids(page) == [f"m_{number}" for number in range(3, 23)]
    assert page["has_more"] is True


def test_is_answering_is_true_until_the_answer_is_saved(
    logged_in_client, new_conversation, ask, wait_until, slow_answers
):
    conversation_id = new_conversation(logged_in_client)

    with ThreadPoolExecutor(max_workers=1) as executor:
        answer = executor.submit(ask, logged_in_client, conversation_id, "유지보수 조건 알려줘")
        # is_answering은 질문을 저장하기 전에 켜진다. 질문이 저장될 때까지 기다린다.
        wait_until(lambda: get_messages(logged_in_client, conversation_id)["messages"])
        during = get_messages(logged_in_client, conversation_id)
        answer.result(timeout=10)
    after = get_messages(logged_in_client, conversation_id)

    assert [(m["role"], m["content"]) for m in during["messages"]] == [("user", "유지보수 조건 알려줘")]
    assert during["is_answering"] is True
    assert [m["role"] for m in after["messages"]] == ["user", "assistant"]
    assert after["is_answering"] is False


@pytest.mark.parametrize("conversation_id", ["c_999", "c_0", "abc", "m_1"])
def test_messages_of_missing_conversation_are_not_found(logged_in_client, conversation_id):
    response = logged_in_client.get(f"/api/conversations/{conversation_id}/messages")

    assert response.status_code == 404
    assert response.json() == {"code": "NOT_FOUND", "message": "대화를 찾을 수 없습니다."}


def test_messages_of_another_consultants_conversation_are_not_found(logged_in_client, register, new_conversation, ask):
    register(OTHER_LOGIN["email"], "박제안", OTHER_LOGIN["password"])
    assert logged_in_client.post("/api/auth/login", json=OTHER_LOGIN).status_code == 200
    others_conversation = new_conversation(logged_in_client)
    ask(logged_in_client, others_conversation, "다른 consultant의 질문")
    assert logged_in_client.post("/api/auth/login", json=LOGIN).status_code == 200

    response = logged_in_client.get(f"/api/conversations/{others_conversation}/messages")

    assert response.status_code == 404
    assert response.json() == {"code": "NOT_FOUND", "message": "대화를 찾을 수 없습니다."}


def test_messages_without_login_are_rejected(app_client):
    response = app_client.get("/api/conversations/c_1/messages")

    assert response.status_code == 401
    assert response.json()["code"] == "NOT_AUTHENTICATED"


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"limit": "many"},
        {"before": "m_999"},  # 없는 message
        {"before": "abc"},
        {"before": "c_1"},
        {"before": ""},
    ],
)
def test_wrong_limit_or_before_is_rejected(logged_in_client, conversation_with_four_messages, params):
    response = logged_in_client.get(f"/api/conversations/{conversation_with_four_messages}/messages", params=params)

    assert response.status_code == 422
    assert response.json() == {"code": "INVALID_INPUT", "message": "요청 값이 올바르지 않습니다."}


def test_before_of_another_conversation_is_rejected(logged_in_client, conversation_with_four_messages, new_conversation, ask):
    other = new_conversation(logged_in_client)
    ask(logged_in_client, other, "다른 대화 질문")  # m_5, m_6

    response = logged_in_client.get(f"/api/conversations/{conversation_with_four_messages}/messages?before=m_5")

    assert response.status_code == 422


@pytest.mark.parametrize(("limit", "expected"), [(1, ["m_4"]), (100, ["m_1", "m_2", "m_3", "m_4"])])
def test_smallest_and_largest_limit_are_accepted(logged_in_client, conversation_with_four_messages, limit, expected):
    assert ids(get_messages(logged_in_client, conversation_with_four_messages, limit=limit)) == expected
