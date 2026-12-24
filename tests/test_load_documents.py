"""공고 적재 명령 python -m src load-documents(docs/BACKLOG.md 4단계). RFP_DATABASE_URL이 있을 때만 실행한다."""

import csv
import datetime
import unicodedata
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import text

SAMPLE = Path(__file__).resolve().parents[1] / "src" / "db" / "sample_documents.csv"

# 데이터 파트 CSV의 열 중 적재하는 24개. 값은 모두 가상이다.
VALID_ROW = {
    "doc_id": "R001",
    "duplicate_of": "",
    "file_name": "가온시청_주차 관제 구축.hwp",
    "agency": "가온시청",
    "project_name": "주차 관제 구축",
    "category": "컨설팅·PMC",
    "domain": "교통;재난·안전",
    "tech_tags": "관제·모니터링",
    "keywords": "주차;관제",
    "budget_krw": "100000000",
    "budget_type": "사업예산",
    "vat_included": "false",
    "budget_page": "4",
    "budget_quote": "사업예산: 100,000,000원",
    "duration_days": "90",
    "duration_basis": "계약일 기준",
    "duration_text": "계약일로부터 90일",
    "duration_page": "3",
    "bid_deadline": "2027-02-01T10:00",
    "deadline_page": "5",
    "deadline_quote": "제출마감: 2027년 2월 1일 10시",
    "notice_no": "20270101000-000",
    "notice_date": "2027-01-11",
    "deadline_source": "문서",
}


def row(doc_id: str, **changes: str) -> dict[str, str]:
    """doc_id와 file_name만 다른 올바른 행. changes로 일부 열을 바꾼다."""
    return {**VALID_ROW, "doc_id": doc_id, "file_name": f"{doc_id}.hwp", **changes}


def write_csv(path: Path, rows: list[dict[str, str]], encoding: str = "utf-8") -> Path:
    with path.open("w", encoding=encoding, newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def stored(database_url: str) -> dict[str, dict]:
    """documents 테이블의 모든 행. key는 doc_id."""
    engine = create_sync_engine(database_url)
    try:
        with engine.connect() as connection:
            rows = connection.execute(text("SELECT * FROM documents")).mappings().all()
            return {row["doc_id"]: dict(row) for row in rows}
    finally:
        engine.dispose()


def test_sample_documents_are_stored_with_typed_values(database_url, load_documents, capsys):
    # 서버를 켠 적 없는 DB에서도 테이블을 만든 뒤 적재한다.
    assert load_documents(SAMPLE) == 0

    assert "OK: 공고 4건 적재 (새로 4, 갱신 0)" in capsys.readouterr().out
    documents = stored(database_url)
    assert sorted(documents) == ["R923", "R931", "R947", "R952"]
    assert documents["R923"] == {
        "doc_id": "R923",
        "duplicate_of": None,
        "file_name": "가온시청_스마트 가로등 통합관제.hwp",
        "agency": "가온시청",
        "project_name": "스마트 가로등 통합관제",
        "category": "신규구축",
        "domain": ["교통", "재난·안전"],
        "tech_tags": ["관제·모니터링", "IoT·센서"],
        "keywords": ["스마트 가로등", "통합관제", "원격 제어", "IoT", "개인정보 암호화"],
        "budget_krw": 350_000_000,
        "budget_type": "사업예산",
        "vat_included": True,
        "budget_page": 12,
        "budget_quote": "사업예산: 350,000,000원 (VAT 포함)",
        "duration_days": 240,
        "duration_basis": "계약일 기준",
        "duration_text": "계약일로부터 8개월",
        "duration_page": 2,
        "bid_deadline_date": datetime.date(2027, 1, 5),
        "bid_deadline_time": datetime.time(17, 0),
        "bid_deadline_raw": "2027-01-05T17:00",
        "deadline_page": 3,
        "deadline_quote": "제출마감: 2027년 1월 5일 17시",
        "deadline_source": "문서",
        "notice_no": "20261201234",
        "notice_date": datetime.date(2026, 12, 1),
    }


def test_blank_values_are_stored_as_null_and_blank_tags_as_empty_list(database_url, load_documents):
    assert load_documents(SAMPLE) == 0

    document = stored(database_url)["R947"]
    assert document["tech_tags"] == []
    assert document["domain"] == ["교육"]
    empty = [name for name, value in document.items() if value is None]
    assert sorted(empty) == [
        "bid_deadline_date",
        "bid_deadline_raw",
        "bid_deadline_time",
        "budget_krw",
        "budget_page",
        "budget_quote",
        "budget_type",
        "deadline_page",
        "deadline_quote",
        "deadline_source",
        "duplicate_of",
        "duration_basis",
        "duration_days",
        "duration_page",
        "duration_text",
        "notice_date",
        "notice_no",
        "vat_included",
    ]


def test_loading_the_same_file_twice_does_not_add_rows(database_url, load_documents, capsys):
    # TC-DOC-01
    assert load_documents(SAMPLE) == 0
    capsys.readouterr()

    assert load_documents(SAMPLE) == 0

    assert "OK: 공고 4건 적재 (새로 0, 갱신 4)" in capsys.readouterr().out
    assert len(stored(database_url)) == 4


def test_changed_values_replace_the_stored_ones(database_url, load_documents, tmp_path, capsys):
    assert load_documents(write_csv(tmp_path / "first.csv", [row("R001"), row("R002")])) == 0
    capsys.readouterr()
    changed = [row("R002", budget_krw="250000000", tech_tags=""), row("R003")]

    assert load_documents(write_csv(tmp_path / "second.csv", changed)) == 0

    assert "OK: 공고 2건 적재 (새로 1, 갱신 1)" in capsys.readouterr().out
    documents = stored(database_url)
    assert documents["R002"]["budget_krw"] == 250_000_000
    assert documents["R002"]["tech_tags"] == []
    # CSV에서 빠진 공고는 지우지 않는다.
    assert sorted(documents) == ["R001", "R002", "R003"]


def test_category_with_middle_dot_is_one_value(database_url, load_documents, tmp_path):
    assert load_documents(write_csv(tmp_path / "documents.csv", [row("R001")])) == 0

    document = stored(database_url)["R001"]
    assert document["category"] == "컨설팅·PMC"
    assert document["domain"] == ["교통", "재난·안전"]


def test_deadline_without_time_keeps_the_date_only(database_url, load_documents, tmp_path):
    assert load_documents(write_csv(tmp_path / "documents.csv", [row("R001", bid_deadline="2027-01-07")])) == 0

    document = stored(database_url)["R001"]
    assert document["bid_deadline_date"] == datetime.date(2027, 1, 7)
    assert document["bid_deadline_time"] is None
    assert document["bid_deadline_raw"] == "2027-01-07"


def test_text_is_trimmed_and_file_name_is_normalized_to_nfc(database_url, load_documents, tmp_path):
    decomposed = unicodedata.normalize("NFD", "가온시청_주차.hwp")
    rows = [row("R001", project_name="주차 관제 구축 ", agency=" 가온시청", file_name=decomposed)]

    assert load_documents(write_csv(tmp_path / "documents.csv", rows)) == 0

    document = stored(database_url)["R001"]
    assert document["project_name"] == "주차 관제 구축"
    assert document["agency"] == "가온시청"
    assert document["file_name"] == unicodedata.normalize("NFC", "가온시청_주차.hwp")
    assert document["file_name"] != decomposed


def test_duplicate_document_may_come_before_the_one_it_points_to(database_url, load_documents, tmp_path):
    rows = [row("R075", duplicate_of="R006"), row("R006")]

    assert load_documents(write_csv(tmp_path / "documents.csv", rows)) == 0

    documents = stored(database_url)
    assert documents["R075"]["duplicate_of"] == "R006"
    assert documents["R006"]["duplicate_of"] is None


def test_columns_that_are_not_stored_are_ignored(database_url, load_documents, tmp_path):
    # 데이터 파트의 파일은 BOM으로 시작하고 저장하지 않는 열도 함께 온다.
    extra = {"verified": "", "budget_check": "본문에 다른 금액", "other_notices": "재공고", "g2b_budget_krw": "999"}

    assert load_documents(write_csv(tmp_path / "documents.csv", [{**row("R001"), **extra}], "utf-8-sig")) == 0

    document = stored(database_url)["R001"]
    assert document["budget_krw"] == 100_000_000
    assert extra.keys().isdisjoint(document)


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("doc_id", "002"),
        ("file_name", ""),
        ("agency", " "),
        ("project_name", ""),
        ("category", ""),
        ("budget_krw", "0"),
        ("budget_krw", "3.5억"),
        ("vat_included", "포함"),
        ("budget_page", "0"),
        ("duration_days", "-30"),
        ("duration_page", "둘째 쪽"),
        ("deadline_page", "1.5"),
        ("bid_deadline", "2027/02/01"),
        ("bid_deadline", "2027-13-01T10:00"),
        ("bid_deadline", "미상"),
        ("notice_date", "2027.01.11"),
        ("duplicate_of", "R999"),
        ("duplicate_of", "R002"),
    ],
)
def test_file_with_a_wrong_value_stores_nothing(database_url, load_documents, tmp_path, capsys, column, value):
    # TC-DOC-08. 틀린 행과 같은 파일에 있는 올바른 행의 변경도 저장하지 않는다.
    assert load_documents(write_csv(tmp_path / "first.csv", [row("R001")])) == 0
    capsys.readouterr()
    rows = [row("R001", budget_krw="999999999"), {**row("R002"), column: value}]

    assert load_documents(write_csv(tmp_path / "second.csv", rows)) == 1

    error = capsys.readouterr().err
    assert "FAIL" in error
    assert column in error
    documents = stored(database_url)
    assert list(documents) == ["R001"]
    assert documents["R001"]["budget_krw"] == 100_000_000


def test_every_wrong_row_is_reported_at_once(database_url, load_documents, tmp_path, capsys):
    rows = [row("R001", budget_krw="0"), row("R002"), row("R003", notice_date="어제")]

    assert load_documents(write_csv(tmp_path / "documents.csv", rows)) == 1

    error = capsys.readouterr().err
    assert "R001: budget_krw" in error
    assert "R003: notice_date" in error
    assert "R002" not in error


def test_file_without_a_required_column_stores_nothing(database_url, load_documents, tmp_path, capsys):
    assert load_documents(write_csv(tmp_path / "first.csv", [row("R001")])) == 0
    capsys.readouterr()
    without_agency = {name: value for name, value in row("R002").items() if name != "agency"}

    assert load_documents(write_csv(tmp_path / "second.csv", [without_agency])) == 1

    error = capsys.readouterr().err
    assert "FAIL" in error
    assert "agency" in error
    assert list(stored(database_url)) == ["R001"]


@pytest.mark.parametrize("column", ["doc_id", "file_name"])
def test_same_doc_id_or_file_name_twice_stores_nothing(database_url, load_documents, tmp_path, capsys, column):
    assert load_documents(write_csv(tmp_path / "first.csv", [row("R001")])) == 0
    capsys.readouterr()
    rows = [row("R002"), {**row("R003"), column: row("R002")[column]}]

    assert load_documents(write_csv(tmp_path / "second.csv", rows)) == 1

    error = capsys.readouterr().err
    assert "FAIL" in error
    assert column in error
    assert list(stored(database_url)) == ["R001"]


def test_file_without_documents_fails(database_url, load_documents, tmp_path, capsys):
    header_only = tmp_path / "documents.csv"
    header_only.write_text(",".join(VALID_ROW) + "\n", encoding="utf-8")

    assert load_documents(header_only) == 1

    assert "FAIL" in capsys.readouterr().err


def test_missing_file_fails(database_url, load_documents, tmp_path, capsys):
    assert load_documents(tmp_path / "none.csv") == 1

    assert "FAIL" in capsys.readouterr().err


def test_documents_without_pdf_are_stored_and_all_listed(pdf_dir, database_url, load_documents, tmp_path, capsys):
    # TC-PDF-06
    (pdf_dir / "R001.pdf").write_bytes(b"%PDF-1.7")

    assert load_documents(write_csv(tmp_path / "documents.csv", [row("R001"), row("R002"), row("R003")])) == 0

    error = capsys.readouterr().err
    assert "2건" in error
    assert "R002: R002.pdf" in error
    assert "R003: R003.pdf" in error
    assert "R001" not in error
    assert list(stored(database_url)) == ["R001", "R002", "R003"]


def test_duplicate_needs_only_the_pdf_of_its_original(pdf_dir, database_url, load_documents, tmp_path, capsys):
    # R002는 R001의 PDF로 보여 주므로 빠진 것이 아니다. R004는 R003의 PDF가 없으므로 R003의 파일만 요청한다.
    (pdf_dir / "R001.pdf").write_bytes(b"%PDF-1.7")
    rows = [row("R001"), row("R002", duplicate_of="R001"), row("R003"), row("R004", duplicate_of="R003")]

    assert load_documents(write_csv(tmp_path / "documents.csv", rows)) == 0

    error = capsys.readouterr().err
    assert "1건" in error
    assert "R003: R003.pdf" in error
    assert "R002" not in error
    assert "R004" not in error


def test_nothing_is_warned_when_every_pdf_exists(pdf_dir, database_url, load_documents, tmp_path, capsys):
    (pdf_dir / "R001.pdf").write_bytes(b"%PDF-1.7")

    assert load_documents(write_csv(tmp_path / "documents.csv", [row("R001")])) == 0

    assert capsys.readouterr().err == ""
