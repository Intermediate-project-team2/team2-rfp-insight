"""모든 endpoint의 mock 응답(docs/BACKLOG.md 1단계). 기대값은 docs/API.md의 예시를 읽어 쓴다."""

import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.main import create_app

API_MD = (Path(__file__).resolve().parents[1] / "docs" / "API.md").read_text(encoding="utf-8")
LOGIN = {"email": "consultant1@example.com", "password": "demo-password"}
QUESTION = {"content": "스마트 가로등 사업 예산 얼마야?"}


def documented_example(number: int, start: str, language: str) -> str:
    """API.md의 `## {number}.` 절에서 start 다음에 처음 나오는 language 예시를 돌려준다."""
    section = re.split(r"^## ", API_MD.split(f"\n## {number}. ")[1], flags=re.MULTILINE)[0]
    return re.search(rf"```{language}\n(.*?)```", section.split(start)[1], re.DOTALL)[1]


def parse_events(text: str) -> list[tuple[str, dict]]:
    return [(e, json.loads(d)) for e, d in re.findall(r"^event: (.+)\ndata: (.+)$", text, re.MULTILINE)]


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr("src.api.endpoints.chat.MOCK_EVENT_INTERVAL_SECONDS", 0)
    return TestClient(create_app())


@pytest.mark.parametrize(
    ("number", "case", "method", "path", "body", "status"),
    [
        (2, "**Case 1", "POST", "/api/auth/login", LOGIN, 200),
        (4, "**Case 1", "GET", "/api/auth/me", None, 200),
        (5, "**Case 1", "POST", "/api/conversations", None, 201),
        (8, "**Case 1", "GET", "/api/conversations", None, 200),
        # Case 1은 has_more가 true라서 mock으로 쓰면 이전 page 요청이 끝나지 않는다.
        (9, "**Case 2", "GET", "/api/conversations/c_7/messages", None, 200),
        (10, "**Case 1", "GET", "/api/documents/R023/metadata", None, 200),
        (11, "**Case 1", "GET", "/api/documents/R023/summary", None, 200),
    ],
)
def test_t1_8_mock_matches_documented_example(client, number, case, method, path, body, status):
    response = client.request(method, path, json=body)
    assert response.status_code == status
    assert response.json() == json.loads(documented_example(number, case, "json"))


def test_t1_9_message_stream_matches_documented_example(client):
    expected = parse_events(documented_example(6, "#### Stream 전체 예시", "text"))
    assert [event for event, _ in expected] == ["accepted", *["status"] * 7, "result"]
    for _ in range(2):
        response = client.post("/api/conversations/c_7/messages", json=QUESTION)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert parse_events(response.text) == expected


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/api/auth/login", {"email": "", "password": ""}),
        ("POST", "/api/conversations/c_7/messages", {"content": ""}),
        ("POST", "/api/conversations/c_7/messages", {"content": "가" * 4001}),
        ("GET", "/api/conversations/c_7/messages?limit=0", None),
        ("GET", "/api/conversations/c_7/messages?limit=101", None),
    ],
)
def test_t1_3_mock_rejects_invalid_request(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_INPUT"


def test_t1_10_raw_document_is_inline_pdf(client):
    response = client.get("/api/documents/R023/raw")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == "inline"
    assert response.content.startswith(b"%PDF-")


def test_t1_11_login_sets_session_cookie_and_logout_deletes_it(client):
    attributes = client.post("/api/auth/login", json=LOGIN).headers["set-cookie"].split("; ")
    assert attributes[0].startswith("session=")
    assert {"HttpOnly", "SameSite=lax", "Path=/", "Max-Age=604800"} <= set(attributes)
    assert client.cookies.get("session")

    response = client.post("/api/auth/logout")
    assert response.status_code == 204
    assert response.content == b""
    assert client.cookies.get("session") is None
