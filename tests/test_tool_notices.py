"""공고를 찾고 metadata를 조회하는 도구(src/agents/tools/notices.py). RFP_DATABASE_URL이 있을 때만 실행한다."""

import json

import pytest

from src.agents.tools.notices import build_notice_tools

MIN_NAME_SIMILARITY = 0.6


@pytest.fixture
def call(sample_documents, with_sessions):
    """도구를 이름으로 불러 (LLM이 받는 내용, 출처 목록)을 돌려주는 함수."""

    def call(name: str, **args):
        async def work(session_factory):
            tools = {tool.name: tool for tool in build_notice_tools(session_factory, MIN_NAME_SIMILARITY)}
            return await tools[name].ainvoke({"type": "tool_call", "name": name, "args": args, "id": "call_1"})

        message = with_sessions(work)
        return json.loads(message.content), message.artifact

    return call


def by_id(sources: list[dict]) -> dict[str, dict]:
    return {source["source_id"]: source for source in sources}


def test_metadata_gives_values_with_the_source_of_each(call):
    content, sources = call("select_metadata_with_doc_ids", doc_ids=["R923"])
    [document] = content["documents"]
    assert document["doc_id"] == "R923"
    assert document["project_name"] == "스마트 가로등 통합관제"
    assert document["agency"] == "가온시청"
    assert document["budget"] == {
        "value_krw": 350_000_000,
        "type": "사업예산",
        "vat_included": True,
        "source_id": "R923:budget",
    }
    assert document["duration"] == {
        "days": 240,
        "text": "계약일로부터 8개월",
        "basis": "계약일 기준",
        "source_id": "R923:duration",
    }
    assert document["deadline"] == {"date": "2027-01-05", "time": "17:00", "source_id": "R923:deadline"}
    assert by_id(sources)["R923:budget"] == {
        "source_id": "R923:budget",
        "doc_id": "R923",
        "title": "스마트 가로등 통합관제",
        "page": 12,
        "text": "사업예산: 350,000,000원 (VAT 포함)",
        "quote_is_text": True,
    }
    assert by_id(sources)["R923:duration"]["page"] == 2
    assert by_id(sources)["R923:duration"]["text"] == "계약일로부터 8개월"
    assert by_id(sources)["R923:deadline"]["page"] == 3
    assert by_id(sources)["R923:deadline"]["text"] == "제출마감: 2027년 1월 5일 17시"


def test_each_document_has_a_source_for_the_document_itself(call):
    _, sources = call("select_metadata_with_doc_ids", doc_ids=["R923"])
    assert by_id(sources)["R923"] == {
        "source_id": "R923",
        "doc_id": "R923",
        "title": "스마트 가로등 통합관제",
        "page": None,
        "text": None,
        "quote_is_text": False,
    }


def test_value_without_a_location_says_so_and_has_no_source(call):
    # 공고번호와 공고일은 위치 컬럼이 없다.
    content, sources = call("select_metadata_with_doc_ids", doc_ids=["R923"])
    notice = content["documents"][0]["notice"]
    assert (notice["no"], notice["date"]) == ("20261201234", "2026-12-01")
    assert notice["source_id"] is None
    assert "retrieve_with_query_and_doc_ids" in notice["location"]
    assert "R923:notice" not in by_id(sources)


def test_value_taken_from_the_procurement_site_tells_what_to_say(call):
    content, sources = call("select_metadata_with_doc_ids", doc_ids=["R952"])
    deadline = content["documents"][0]["deadline"]
    assert (deadline["date"], deadline["time"]) == ("2027-01-20", "10:00")
    assert deadline["source_id"] is None
    assert deadline["origin"] == "나라장터"
    assert deadline["if_not_found_say"] == "나라장터 기준이며 공고 문서에서는 위치를 찾지 못했습니다."
    assert "R952:deadline" not in by_id(sources)
    # 예산은 문서에 있다.
    assert by_id(sources)["R952:budget"]["page"] == 5


def test_empty_values_are_null_without_sources(call):
    content, sources = call("select_metadata_with_doc_ids", doc_ids=["R947"])
    document = content["documents"][0]
    assert (document["budget"], document["duration"], document["deadline"], document["notice"]) == (None,) * 4
    assert list(by_id(sources)) == ["R947"]


def test_several_documents_are_returned_and_unknown_ones_are_listed(call):
    content, _ = call("select_metadata_with_doc_ids", doc_ids=["R931", "R999", "R923"])
    assert [document["doc_id"] for document in content["documents"]] == ["R923", "R931"]
    assert content["not_found"] == ["R999"]


def test_notices_are_found_by_keyword_and_deadline(call):
    content, sources = call("select_rfp_with_metadata", keywords=["가로등"], deadline_to="2027-01-10")
    assert [document["doc_id"] for document in content["documents"]] == ["R923", "R931"]
    assert (content["total"], content["missing_value_count"]) == (2, 0)
    assert content["documents"][0]["keyword_matches"] == 1
    assert by_id(sources)["R931:deadline"]["page"] == 4


def test_nothing_found_is_said_plainly(call):
    content, sources = call("select_rfp_with_metadata", keywords=["가로등"], budget_min=10_000_000_000)
    assert (content["total"], content["documents"], sources) == (0, [], [])
    assert "조건에 맞는 공고가 없습니다" in content["note"]


def test_duration_is_given_in_months(call):
    # 데이터는 1개월을 30일로 저장한다. 8개월 = 240일.
    content, _ = call("select_rfp_with_metadata", duration_months_max=8)
    assert [document["doc_id"] for document in content["documents"]] == ["R923", "R952"]
    # R947은 사업기간이 없다.
    assert content["missing_value_count"] == 1
    assert "1건" in content["note"]


def test_similar_names_come_with_scores(call):
    content, _ = call("select_rfp_with_metadata", agency="가온시청", project_name="가로등 유지보수")
    first, second = content["documents"]
    assert (first["doc_id"], second["doc_id"]) == ("R931", "R923")
    assert (first["agency_similarity"], first["project_name_similarity"]) == (1.0, 1.0)
    assert second["project_name_similarity"] < 1.0


def test_sort_and_limit(call):
    content, _ = call("select_rfp_with_metadata", sort="budget_desc", limit=1)
    assert [document["doc_id"] for document in content["documents"]] == ["R931"]
    assert content["total"] == 3
    assert "1건만" in content["note"]


@pytest.mark.parametrize(
    "args",
    [{"limit": 0}, {"limit": 21}, {"category": "개발"}, {"domain": "IT"}, {"deadline_to": "1월 10일"}, {"sort": "newest"}],
)
def test_wrong_argument_is_rejected(call, args):
    with pytest.raises(Exception, match="validation error"):
        call("select_rfp_with_metadata", **args)


@pytest.mark.parametrize(
    "args",
    [
        # DB의 BIGINT(예산)와 INTEGER(사업기간의 일수)에 들어가지 않는 값
        {"budget_min": 2**63},
        {"budget_max": 2**63},
        {"duration_months_min": 1e300},
        {"duration_months_max": 1200.5},
    ],
)
def test_number_too_large_to_search_with_is_rejected(call, args):
    from pydantic import ValidationError

    # ValidationError여야 run_tools가 LLM에게 인자를 고치라고 알려 준다. 다른 오류는 답변 실패로 끝난다.
    with pytest.raises(ValidationError):
        call("select_rfp_with_metadata", **args)


def test_largest_numbers_are_accepted(call):
    content, _ = call("select_rfp_with_metadata", budget_min=2**63 - 1)
    assert content["total"] == 0
    content, _ = call("select_rfp_with_metadata", duration_months_min=1200)
    assert content["total"] == 0
