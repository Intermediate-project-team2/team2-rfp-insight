"""공고 metadata 조회(docs/BACKLOG.md 4단계). 기대값은 docs/API.md의 예시를 읽어 쓴다. RFP_DATABASE_URL이 있을 때만 실행한다."""

import asyncio
import json
from pathlib import Path

import pytest

from src.db import crud
from src.db.database import create_engine, create_session_factory

SAMPLE = Path(__file__).resolve().parents[1] / "src" / "db" / "sample_documents.csv"
METADATA = 10  # API.md의 `## 10. GET /documents/{doc_id}/metadata`


@pytest.fixture
def sample_documents(app_client, load_documents) -> None:
    """가상 공고 R023, R031, R047."""
    assert load_documents(SAMPLE) == 0


@pytest.mark.parametrize(("doc_id", "case"), [("R023", "**Case 1"), ("R047", "**Case 2")])
def test_metadata_matches_documented_example(logged_in_client, sample_documents, documented_example, doc_id, case):
    # TC-DOC-02, TC-DOC-03
    response = logged_in_client.get(f"/api/documents/{doc_id}/metadata")

    assert response.status_code == 200
    assert response.json() == json.loads(documented_example(METADATA, case, "json"))


def test_metadata_is_the_requested_document(logged_in_client, sample_documents):
    response = logged_in_client.get("/api/documents/R031/metadata")

    assert response.status_code == 200
    body = response.json()
    assert body["project_name"] == "스마트 가로등 유지보수"
    assert body["budget_krw"] == 480_000_000
    assert body["bid_deadline_time"] == "15:00:00"


def test_unknown_document_is_not_found(logged_in_client, sample_documents, documented_example):
    # TC-DOC-06
    response = logged_in_client.get("/api/documents/R999/metadata")

    assert response.status_code == 404
    assert response.json() == json.loads(documented_example(METADATA, "**Case 3", "json"))


def test_duplicate_document_returns_its_own_values(logged_in_client, load_documents, tmp_path):
    # TC-DOC-09. R075는 R006과 내용이 같지만 자기 파일 이름으로 조회된다.
    lines = SAMPLE.read_text(encoding="utf-8").splitlines()
    original = lines[1].replace("R023", "R006", 1)
    duplicate = lines[1].replace("R023,,가온시청_스마트 가로등 통합관제.hwp", "R075,R006,다른 이름.hwp", 1)
    path = tmp_path / "documents.csv"
    path.write_text("\n".join([lines[0], original, duplicate]) + "\n", encoding="utf-8")
    assert load_documents(path) == 0

    response = logged_in_client.get("/api/documents/R075/metadata")

    assert response.status_code == 200
    body = response.json()
    assert body["doc_id"] == "R075"
    assert body["duplicate_of"] == "R006"
    assert body["file_name"] == "다른 이름.hwp"
    assert body["project_name"] == "스마트 가로등 통합관제"


def test_get_documents_returns_existing_ones_in_doc_id_order(app_client, load_documents, database_url):
    # 5단계의 metadata 도구가 쓰는 조회. 없는 doc_id는 건너뛴다.
    assert load_documents(SAMPLE) == 0

    async def run() -> list[str]:
        engine = create_engine(database_url)
        try:
            async with create_session_factory(engine)() as session:
                documents = await crud.get_documents(session, ["R047", "R999", "R023"])
                return [document.doc_id for document in documents]
        finally:
            await engine.dispose()

    assert asyncio.run(run()) == ["R023", "R047"]
