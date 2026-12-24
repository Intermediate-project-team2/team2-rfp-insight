"""공고 metadata와 PDF 조회(docs/BACKLOG.md 4, 8단계). 기대값은 docs/API.md의 예시를 읽어 쓴다. RFP_DATABASE_URL이 있을 때만 실행한다."""

import asyncio
import csv
import json
import unicodedata
from pathlib import Path

import pytest

from src.db import crud
from src.db.database import create_engine, create_session_factory

SAMPLE = Path(__file__).resolve().parents[1] / "src" / "db" / "sample_documents.csv"
RAW = 7  # API.md의 `## 7. GET /documents/{doc_id}/raw`
METADATA = 10  # API.md의 `## 10. GET /documents/{doc_id}/metadata`


@pytest.mark.parametrize(("doc_id", "case"), [("R923", "**Case 1"), ("R947", "**Case 2")])
def test_metadata_matches_documented_example(logged_in_client, sample_documents, documented_example, doc_id, case):
    # TC-DOC-02, TC-DOC-03
    response = logged_in_client.get(f"/api/documents/{doc_id}/metadata")

    assert response.status_code == 200
    assert response.json() == json.loads(documented_example(METADATA, case, "json"))


def test_metadata_is_the_requested_document(logged_in_client, sample_documents):
    response = logged_in_client.get("/api/documents/R931/metadata")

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
    original = lines[1].replace("R923", "R006", 1)
    duplicate = lines[1].replace("R923,,가온시청_스마트 가로등 통합관제.hwp", "R075,R006,다른 이름.hwp", 1)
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
                documents = await crud.get_documents(session, ["R947", "R999", "R923"])
                return [document.doc_id for document in documents]
        finally:
            await engine.dispose()

    assert asyncio.run(run()) == ["R923", "R947"]


def test_raw_returns_the_pdf_of_the_requested_document(pdf_dir, logged_in_client, sample_documents):
    # TC-PDF-01. 원본이 hwp인 공고는 이름이 같은 변환 PDF를 받는다.
    (pdf_dir / "가온시청_스마트 가로등 통합관제.pdf").write_bytes(b"%PDF-1.7 control")
    (pdf_dir / "가온시청_스마트 가로등 유지보수.pdf").write_bytes(b"%PDF-1.7 maintenance")

    response = logged_in_client.get("/api/documents/R931/raw")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == "inline"
    assert response.content == b"%PDF-1.7 maintenance"


def test_raw_finds_pdf_whose_name_is_stored_as_nfd(pdf_dir, logged_in_client, sample_documents):
    # macOS에서 복사한 파일. DB의 file_name은 NFC다. macOS는 둘을 같은 이름으로 보므로 Linux(CI)에서만 구분된다.
    name = unicodedata.normalize("NFD", "가온시청_스마트 가로등 통합관제.pdf")
    (pdf_dir / name).write_bytes(b"%PDF-1.7 control")

    response = logged_in_client.get("/api/documents/R923/raw")

    assert response.status_code == 200
    assert response.content == b"%PDF-1.7 control"


def load_duplicate(load_documents, tmp_path) -> None:
    """가상 공고 4건에 R923과 중복인 R931을 만들어 적재한다."""
    with SAMPLE.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    rows[1]["duplicate_of"] = "R923"
    path = tmp_path / "duplicate.csv"
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    assert load_documents(path) == 0


def test_raw_of_duplicate_returns_the_pdf_of_its_original(pdf_dir, logged_in_client, load_documents, tmp_path):
    # TC-PDF-07. 데이터 파트는 중복 공고의 PDF를 주지 않는다.
    load_duplicate(load_documents, tmp_path)
    (pdf_dir / "가온시청_스마트 가로등 통합관제.pdf").write_bytes(b"%PDF-1.7 control")

    response = logged_in_client.get("/api/documents/R931/raw")

    assert response.status_code == 200
    assert response.content == b"%PDF-1.7 control"


def test_raw_of_duplicate_is_not_found_when_the_original_has_no_pdf(
    pdf_dir, logged_in_client, load_documents, tmp_path, documented_example
):
    load_duplicate(load_documents, tmp_path)

    response = logged_in_client.get("/api/documents/R931/raw")

    assert response.status_code == 404
    assert response.json() == json.loads(documented_example(RAW, "**Case 3", "json"))


def test_raw_of_unknown_document_is_not_found(pdf_dir, logged_in_client, sample_documents, documented_example):
    # TC-PDF-02
    response = logged_in_client.get("/api/documents/R999/raw")

    assert response.status_code == 404
    assert response.json() == json.loads(documented_example(RAW, "**Case 2", "json"))


def test_raw_without_pdf_file_is_not_found_and_logged(
    pdf_dir, logged_in_client, sample_documents, documented_example, caplog
):
    # TC-PDF-03
    response = logged_in_client.get("/api/documents/R923/raw")

    assert response.status_code == 404
    assert response.json() == json.loads(documented_example(RAW, "**Case 3", "json"))
    assert any(record.levelname == "WARNING" and "R923" in record.getMessage() for record in caplog.records)


def test_raw_without_login_is_rejected(pdf_dir, app_client, sample_documents):
    # TC-PDF-05
    (pdf_dir / "가온시청_스마트 가로등 통합관제.pdf").write_bytes(b"%PDF-1.7 control")

    response = app_client.get("/api/documents/R923/raw")

    assert response.status_code == 401
    assert response.json()["code"] == "NOT_AUTHENTICATED"
