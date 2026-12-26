"""본문 검색 도구(src/agents/tools/retrieve.py). RFP_DATABASE_URL이 있을 때만 실행한다."""

import json

import pytest

from src.agents.tools.retrieve import build_retrieve_tool
from src.retrieval.contract import RetrievedChunk
from src.retrieval.sample_retriever import SampleRetriever


@pytest.fixture
def call(sample_documents, with_sessions):
    def call(retriever=None, top_k: int = 4, **args):
        async def work(session_factory):
            tool = build_retrieve_tool(retriever or SampleRetriever(), session_factory, top_k)
            return await tool.ainvoke({"type": "tool_call", "name": tool.name, "args": args, "id": "call_1"})

        message = with_sessions(work)
        return json.loads(message.content), message.artifact

    return call


def test_chunks_are_returned_with_title_and_page(call):
    content, sources = call(query="보안 요구사항", doc_ids=["R923"])
    chunks = content["chunks"]
    assert {chunk["source_id"] for chunk in chunks} >= {"R923#0006", "R923#0007"}
    first = next(chunk for chunk in chunks if chunk["source_id"] == "R923#0006")
    assert first == {
        "source_id": "R923#0006",
        "doc_id": "R923",
        "project_name": "스마트 가로등 통합관제",
        "page_start": 31,
        "page_end": 31,
        "text": "보안 요구사항\n개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다.",
    }
    source = next(source for source in sources if source["source_id"] == "R923#0006")
    assert source == {
        "source_id": "R923#0006",
        "doc_id": "R923",
        "title": "스마트 가로등 통합관제",
        "page": 31,
        "text": "보안 요구사항\n개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다.",
        "quote_is_text": False,
        "spans": [],
    }


def test_search_is_limited_to_the_given_documents(call):
    content, _ = call(query="보안 요구사항", doc_ids=["R947"])
    assert {chunk["doc_id"] for chunk in content["chunks"]} == {"R947"}


def test_without_doc_ids_every_document_is_searched(call):
    content, _ = call(query="보안 요구사항")
    assert {chunk["doc_id"] for chunk in content["chunks"]} == {"R923", "R947"}


def test_top_k_comes_from_settings_not_from_the_model(call):
    content, _ = call(query="보안 요구사항", top_k=1)
    assert len(content["chunks"]) == 1
    assert set(build_retrieve_tool(SampleRetriever(), None, 1).args) == {"query", "doc_ids"}


def test_every_chunk_is_returned_however_low_its_score(call):
    # 관련 없는 결과를 거르는 것은 6단계의 grade다.
    class LowScores:
        async def retrieve(self, query, doc_ids=None, top_k=4):
            return [
                RetrievedChunk(chunk_id="R923#0003", doc_id="R923", text="제출방식", page_start=5, page_end=5, score=0.01)
            ]

    content, sources = call(retriever=LowScores(), query="아무 질문")
    assert [chunk["source_id"] for chunk in content["chunks"]] == ["R923#0003"]
    assert len(sources) == 1


def test_spans_go_to_the_source_but_not_to_the_model(call):
    # spans는 answer node가 인용문이 있는 page를 찾을 때 쓴다. LLM이 읽는 도구 결과에는 넣지 않는다.
    spans = [("\n\n", 5, 0, 2), ("\n\n", 6, 0, 2)]

    class TwoPages:
        async def retrieve(self, query, doc_ids=None, top_k=4):
            return [
                RetrievedChunk(
                    chunk_id="R923#0003", doc_id="R923", text="제출\n\n방식", page_start=5, page_end=6, score=0.9, spans=spans
                )
            ]

    content, sources = call(retriever=TwoPages(), query="제출방식")
    assert set(content["chunks"][0]) == {"source_id", "doc_id", "project_name", "page_start", "page_end", "text"}
    # page는 아직 quote가 없으므로 시작 page다.
    assert (sources[0]["page"], sources[0]["spans"]) == (5, spans)


def test_no_result_is_said_plainly(call):
    content, sources = call(query="블록체인")
    assert (content["chunks"], sources) == ([], [])
    assert "검색 결과가 없습니다" in content["note"]
