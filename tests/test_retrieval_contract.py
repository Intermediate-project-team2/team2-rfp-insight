"""검색 계약(docs/BACKLOG.md 0단계). 실제 검색도 RETRIEVERS에 추가해 같은 테스트를 통과해야 한다."""

import asyncio

import pytest
from pydantic import ValidationError

from src.retrieval.contract import RetrievedChunk
from src.retrieval.sample_retriever import SampleRetriever


def chroma_retriever(spans=None):
    from langchain_core.documents import Document

    from src.embeddings.demo_embeddings import DemoEmbeddings
    from src.retrieval.chroma_retriever import ChromaRetriever
    from src.vectorstore.memory import build_store

    chunks = [
        Document(page_content=f"[출처]\n{text}", metadata={
            "chunk_id": f"{doc_id}#{page}", "doc_id": doc_id, "page": page, "page_end": page,
        })
        for doc_id, page, text in [
            ("R923", 31, "개인정보 암호화 저장"),
            ("R923", 12, "사업예산"),
            ("R931", 3, "사업예산 및 기간"),
        ]
    ]
    return ChromaRetriever(build_store(chunks, DemoEmbeddings()), spans=spans)


def parent_child_retriever():
    """child 하나가 parent 하나에 속한 가장 단순한 모양. 합치는 규칙은 test_chroma_store.py에서 본다."""
    from src.retrieval.chroma_retriever import ParentChildRetriever

    parents = [
        RetrievedChunk(chunk_id=f"{doc_id}#{page}:parent", doc_id=doc_id, text=text, page_start=page, page_end=page, score=0)
        for doc_id, page, text in [
            ("R923", 31, "개인정보 암호화 저장과 접근 통제"),
            ("R923", 12, "사업예산과 지급 조건"),
            ("R931", 3, "사업예산 및 기간과 장소"),
        ]
    ]
    parent_of = {parent.chunk_id.removesuffix(":parent"): parent for parent in parents}
    return ParentChildRetriever(chroma_retriever(), parent_of, candidate_k=20)


RETRIEVERS = [SampleRetriever, chroma_retriever, parent_child_retriever]


@pytest.fixture(params=RETRIEVERS)
def retrieve(request):
    retriever = request.param()

    def run(query, **kwargs):
        return asyncio.run(retriever.retrieve(query, **kwargs))

    return run


def test_related_chunks_are_sorted_by_score(retrieve):
    chunks = retrieve("개인정보 암호화 저장")
    scores = [chunk.score for chunk in chunks]
    assert (chunks[0].doc_id, chunks[0].page_start) == ("R923", 31)
    assert len(set(scores)) > 1
    assert scores == sorted(scores, reverse=True)


def test_doc_ids_limit_the_search(retrieve):
    assert {chunk.doc_id for chunk in retrieve("사업예산", top_k=10)} >= {"R923", "R931"}
    assert {chunk.doc_id for chunk in retrieve("사업예산", doc_ids=["R931"], top_k=10)} == {"R931"}


@pytest.mark.parametrize("kwargs", [
    {"query": "사업예산", "doc_ids": []},
    {"query": "사업예산", "doc_ids": ["R999"]},
])
def test_no_match_returns_empty_list(retrieve, kwargs):
    assert retrieve(**kwargs) == []


def test_sample_returns_empty_for_unmatched_keywords():
    assert asyncio.run(SampleRetriever().retrieve("블록체인")) == []


def test_top_k_limits_the_number_of_chunks(retrieve):
    assert len(retrieve("사업예산", top_k=1)) == 1


def test_spans_are_empty_when_the_retriever_has_none(retrieve):
    # spans는 인용문이 있는 page를 찾을 때만 쓴다. 없는 검색 구현은 빈 리스트를 돌려준다.
    chunks = retrieve("사업예산", top_k=10)
    assert chunks and all(chunk.spans == [] for chunk in chunks)


def test_chroma_retriever_adds_spans_by_chunk_id():
    spans = {"R923#31": [("\n\n", 31, 0, 10)], "R923#12": [("\n\n", 12, 0, 4)], "R931#3": [("\n\n", 3, 0, 9)]}
    chunks = asyncio.run(chroma_retriever(spans).retrieve("개인정보 암호화 저장", top_k=1))
    assert (chunks[0].chunk_id, chunks[0].spans) == ("R923#31", [("\n\n", 31, 0, 10)])


def test_chunk_missing_from_the_spans_table_is_an_error():
    # 색인과 청크 파일이 어긋난 것이다. page_start로 조용히 넘기지 않는다.
    with pytest.raises(ValueError, match="R923#31"):
        asyncio.run(chroma_retriever({}).retrieve("개인정보 암호화 저장", top_k=1))


@pytest.mark.parametrize("pages", [(0, 1), (3, 2)])
def test_invalid_pages_are_rejected(pages):
    with pytest.raises(ValidationError):
        RetrievedChunk(
            chunk_id="R923#0001", doc_id="R923", text="본문",
            page_start=pages[0], page_end=pages[1], score=1.0,
        )
