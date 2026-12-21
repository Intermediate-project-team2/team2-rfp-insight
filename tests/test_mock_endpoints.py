"""아직 mock인 endpoint의 응답(docs/BACKLOG.md 1단계). 기대값은 docs/API.md의 예시를 읽어 쓴다.

login 확인은 dependency_overrides로 통과시켜 DB 없이 실행한다. 실제로 구현한 endpoint는 여기서 지운다.
"""

import json

import pytest
from fastapi.testclient import TestClient

from src.api.deps import current_consultant_id
from src.main import create_app


@pytest.fixture
def client():
    app = create_app()
    app.dependency_overrides[current_consultant_id] = lambda: 1
    return TestClient(app)


@pytest.mark.parametrize(
    ("number", "case", "method", "path", "body", "status"),
    [
        (8, "**Case 1", "GET", "/api/conversations", None, 200),
        (11, "**Case 1", "GET", "/api/documents/R023/summary", None, 200),
    ],
)
def test_mock_matches_documented_example(client, documented_example, number, case, method, path, body, status):
    response = client.request(method, path, json=body)
    assert response.status_code == status
    assert response.json() == json.loads(documented_example(number, case, "json"))


def test_raw_document_is_inline_pdf(client):
    response = client.get("/api/documents/R023/raw")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == "inline"
    assert response.content.startswith(b"%PDF-")
