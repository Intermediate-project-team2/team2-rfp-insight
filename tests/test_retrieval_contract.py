"""검색 계약(docs/BACKLOG.md 0단계). 실제 검색도 RETRIEVERS에 추가해 같은 테스트를 통과해야 한다."""

import asyncio

import pytest
from pydantic import ValidationError

from src.retrieval.contract import RetrievedChunk
from src.retrieval.sample import SampleRetriever

RETRIEVERS = [SampleRetriever]


@pytest.fixture(params=RETRIEVERS)
def retrieve(request):
    retriever = request.param()

    def run(query, **kwargs):
        return asyncio.run(retriever.retrieve(query, **kwargs))

    return run


def test_t0_1_related_chunks_are_sorted_by_score(retrieve):
    chunks = retrieve("개인정보 암호화 저장")
    scores = [chunk.score for chunk in chunks]
    assert (chunks[0].doc_id, chunks[0].page_start) == ("R023", 31)
    assert len(set(scores)) > 1
    assert scores == sorted(scores, reverse=True)


def test_t0_2_doc_ids_limit_the_search(retrieve):
    assert {chunk.doc_id for chunk in retrieve("사업예산", top_k=10)} >= {"R023", "R031"}
    assert {chunk.doc_id for chunk in retrieve("사업예산", doc_ids=["R031"], top_k=10)} == {"R031"}


@pytest.mark.parametrize("kwargs", [
    {"query": "블록체인"},
    {"query": "사업예산", "doc_ids": []},
    {"query": "사업예산", "doc_ids": ["R999"]},
])
def test_t0_3_no_match_returns_empty_list(retrieve, kwargs):
    assert retrieve(**kwargs) == []


def test_t0_4_top_k_limits_the_number_of_chunks(retrieve):
    assert len(retrieve("사업예산", top_k=1)) == 1


@pytest.mark.parametrize("pages", [(0, 1), (3, 2)])
def test_t0_5_invalid_pages_are_rejected(pages):
    with pytest.raises(ValidationError):
        RetrievedChunk(
            chunk_id="R023#0001", doc_id="R023", text="본문",
            page_start=pages[0], page_end=pages[1], score=1.0,
        )
