"""조건으로 공고 찾기(crud.search_documents). RFP_DATABASE_URL이 있을 때만 실행한다."""

import asyncio
from datetime import date, time

import pytest

from src.db import crud
from src.db.database import create_engine, create_session_factory
from src.db.models import Document

MIN_NAME_SIMILARITY = 0.6


def document(doc_id: str, agency: str, project_name: str, **changes) -> dict:
    values = {column.name: None for column in Document.__table__.columns}
    values.update(
        doc_id=doc_id,
        file_name=f"{doc_id}.hwp",
        agency=agency,
        project_name=project_name,
        category="신규구축",
        domain=[],
        tech_tags=[],
        keywords=[],
    )
    values.update(changes)
    return values


DOCUMENTS = [
    document(
        "R001",
        "가온시청",
        "스마트 가로등 통합관제",
        domain=["교통", "재난·안전"],
        tech_tags=["관제·모니터링", "IoT·센서"],
        keywords=["스마트 가로등", "통합관제", "원격 제어"],
        budget_krw=350_000_000,
        duration_days=240,
        bid_deadline_date=date(2027, 1, 5),
        bid_deadline_time=time(17, 0),
    ),
    document(
        "R002",
        "가온시청",
        "스마트 가로등 유지보수",
        category="유지보수",
        domain=["교통"],
        tech_tags=["관제·모니터링"],
        keywords=["스마트 가로등", "유지보수", "장애 대응"],
        budget_krw=480_000_000,
        duration_days=360,
        bid_deadline_date=date(2027, 1, 7),
        bid_deadline_time=time(15, 0),
    ),
    # 예산, 사업기간, 마감이 모두 비어 있는 공고
    document(
        "R003",
        "나래대학교",
        "학사정보시스템 고도화",
        category="고도화",
        domain=["교육"],
        keywords=["학사정보", "수강신청"],
    ),
    document(
        "R004",
        "수협중앙회",
        "강릉어선안전조업국 상황관제시스템 구축",
        domain=["재난·안전"],
        tech_tags=["관제·모니터링"],
        keywords=["어선안전", "상황관제"],
        budget_krw=1_200_000_000,
        duration_days=150,
        bid_deadline_date=date(2027, 2, 1),
    ),
    # R001과 내용이 같은 공고
    document("R005", "가온시청", "스마트 가로등 통합관제", duplicate_of="R001", keywords=["스마트 가로등"]),
    document("R006", "한국전기안전공사", "전기안전 관제시스템 보안 모듈 개발", domain=["환경·에너지·수자원"]),
]


@pytest.fixture
def search(app_client, database_url):
    """공고 6건을 넣고, 조건을 받아 (doc_id 목록, 결과)를 돌려주는 함수."""

    async def run(work):
        engine = create_engine(database_url)
        try:
            async with create_session_factory(engine)() as session:
                result = await work(session)
                await session.commit()
                return result
        finally:
            await engine.dispose()

    asyncio.run(run(lambda session: crud.upsert_documents(session, DOCUMENTS)))

    def search(**conditions):
        conditions.setdefault("min_name_similarity", MIN_NAME_SIMILARITY)
        result = asyncio.run(run(lambda session: crud.search_documents(session, **conditions)))
        return [match.document.doc_id for match in result.matches], result

    return search


def test_without_conditions_every_document_except_duplicates_is_returned(search):
    doc_ids, result = search()
    assert doc_ids == ["R001", "R002", "R003", "R004", "R006"]
    assert (result.total, result.missing) == (5, 0)


def test_project_name_is_found_even_when_spacing_differs(search):
    doc_ids, result = search(project_name="스마트가로등 통합 관제")
    assert doc_ids == ["R001"]
    assert result.matches[0].project_name_similarity == 1.0
    assert result.matches[0].agency_similarity is None


def test_project_name_is_found_when_only_similar(search):
    doc_ids, result = search(project_name="강릉어선안전국 상황관제 구축")
    assert doc_ids == ["R004"]
    assert MIN_NAME_SIMILARITY <= result.matches[0].project_name_similarity < 1.0


def test_agency_finds_every_document_of_that_agency(search):
    doc_ids, result = search(agency="가온시청")
    assert doc_ids == ["R001", "R002"]
    assert [match.agency_similarity for match in result.matches] == [1.0, 1.0]


def test_agency_is_also_looked_up_in_project_names(search):
    # 사용자가 기관처럼 부르는 이름이 사업명에만 있는 공고가 있다.
    doc_ids, _ = search(agency="강릉어선안전국")
    assert doc_ids == ["R004"]


def test_one_matching_name_is_enough_and_both_matching_comes_first(search):
    doc_ids, result = search(agency="가온시청", project_name="유지보수")
    assert doc_ids == ["R002", "R001"]
    assert result.matches[1].agency_similarity == 1.0
    assert result.matches[1].project_name_similarity < MIN_NAME_SIMILARITY


def test_similar_name_of_another_agency_is_not_returned(search):
    doc_ids, result = search(agency="한국전력공사")
    assert doc_ids == []
    assert result.total == 0


def test_lower_threshold_returns_weaker_matches(search):
    doc_ids, _ = search(agency="한국전력공사", min_name_similarity=0.3)
    assert doc_ids == ["R006"]


def test_keyword_is_found_in_project_name_keywords_domain_and_tech_tags(search):
    assert search(keywords=["가로등"])[0] == ["R001", "R002"]
    assert search(keywords=["수강신청"])[0] == ["R003"]
    assert search(keywords=["교육"])[0] == ["R003"]
    assert search(keywords=["IoT"])[0] == ["R001"]


def test_keyword_ignores_spacing_and_letter_case(search):
    assert search(keywords=["스마트가로등"])[0] == ["R001", "R002"]
    assert search(keywords=["iot 센서"])[0] == ["R001"]


def test_documents_matching_more_keywords_come_first(search):
    doc_ids, result = search(keywords=["가로등", "유지보수"])
    assert doc_ids == ["R002", "R001"]
    assert [match.keyword_matches for match in result.matches] == [2, 1]


def test_keyword_that_no_document_has_returns_nothing(search):
    doc_ids, result = search(keywords=["블록체인"])
    assert (doc_ids, result.total) == ([], 0)


def test_category_and_domain_must_be_exactly_equal(search):
    assert search(category="유지보수")[0] == ["R002"]
    assert search(domain="교통")[0] == ["R001", "R002"]
    assert search(domain="재난·안전", category="신규구축")[0] == ["R001", "R004"]
    assert search(domain="안전")[0] == []


def test_budget_range_includes_both_ends_and_counts_documents_without_budget(search):
    doc_ids, result = search(budget_min=480_000_000, budget_max=1_200_000_000)
    assert doc_ids == ["R002", "R004"]
    # R003, R006은 예산이 없다.
    assert (result.total, result.missing) == (2, 2)


def test_duration_range_is_in_days(search):
    doc_ids, result = search(duration_days_max=240)
    assert doc_ids == ["R001", "R004"]
    assert result.missing == 2
    assert search(duration_days_min=241)[0] == ["R002"]


def test_deadline_range_compares_the_date(search):
    doc_ids, result = search(deadline_from=date(2027, 1, 5), deadline_to=date(2027, 1, 7))
    assert doc_ids == ["R001", "R002"]
    assert result.missing == 2


def test_missing_counts_only_documents_that_pass_the_other_conditions(search):
    doc_ids, result = search(keywords=["학사정보"], budget_min=1)
    assert (doc_ids, result.total, result.missing) == ([], 0, 1)


def test_sort_by_budget_leaves_out_documents_without_budget(search):
    doc_ids, result = search(sort="budget_desc")
    assert doc_ids == ["R004", "R002", "R001"]
    assert (result.total, result.missing) == (3, 2)
    assert search(sort="budget_asc")[0] == ["R001", "R002", "R004"]


def test_sort_by_deadline(search):
    assert search(sort="deadline_asc")[0] == ["R001", "R002", "R004"]
    assert search(sort="deadline_desc")[0] == ["R004", "R002", "R001"]


def test_limit_cuts_the_list_but_not_the_total(search):
    doc_ids, result = search(sort="budget_desc", limit=1)
    assert doc_ids == ["R004"]
    assert result.total == 3


def test_duplicate_documents_are_never_returned(search):
    doc_ids, _ = search(project_name="스마트 가로등 통합관제", keywords=["스마트 가로등"])
    assert "R005" not in doc_ids
    assert doc_ids[0] == "R001"
