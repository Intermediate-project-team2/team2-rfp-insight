import asyncio
from unittest.mock import AsyncMock

import pytest
from langchain_core.documents import Document

from src.embeddings.demo_embeddings import DemoEmbeddings
from src.retrieval.chroma_retriever import ChromaRetriever, ParentChildRetriever
from src.retrieval.context import format_context
from src.retrieval.contract import RetrievedChunk
from src.retrieval.filters import filter_doc_ids
from src.vectorstore.memory import build_store


def test_chroma_isolation_and_filters():
    first = Document(page_content="[서울시]\n예산", metadata={
        "doc_id": "a", "chunk_id": "a#1", "page": 1, "page_end": 2,
        "agency": "서울시", "title": "도로 정비",
    })
    second = Document(page_content="[부산시]\n공사", metadata={
        "doc_id": "b", "chunk_id": "b#1", "page": 3, "page_end": 3,
        "agency": "부산시", "title": "도로 건설",
    })
    docs = {d.metadata["doc_id"]: d.metadata for d in (first, second)}
    retriever = ChromaRetriever(build_store([first, second], DemoEmbeddings()))
    other = ChromaRetriever(build_store([second], DemoEmbeddings()))
    hits = asyncio.run(retriever.retrieve("예산", top_k=1))
    assert hits[0].doc_id == "a"
    assert format_context(hits, docs) == "[a | 서울시 | 도로 정비 | p.1-2]\n예산"
    assert asyncio.run(other.retrieve("예산"))[0].doc_id == "b"
    ids = filter_doc_ids(docs, threshold=0.75, agency="부 산", title="도로건설")
    assert ids == ["b"]
    assert asyncio.run(retriever.retrieve("예산", ids))[0].doc_id == "b"
    assert filter_doc_ids(docs, threshold=0.75, agency="서울", title="건설") == []
    assert filter_doc_ids(docs, threshold=0.75) is None


def test_aliases_body_score_and_empty_scope():
    store = AsyncMock()
    doc = Document(page_content="[머리말]\n첫 줄\n둘째 줄", metadata={
        "doc_id": "R006", "chunk_id": "R006#1", "page": 2, "page_end": 3,
    })
    store.asimilarity_search_with_score.return_value = [(doc, 0.25)]
    retriever = ChromaRetriever(store, {"R075": "R006"})
    assert asyncio.run(retriever.retrieve("예산", [])) == []
    store.asimilarity_search_with_score.assert_not_awaited()
    hit, = asyncio.run(retriever.retrieve("예산", ["R075", "R006"], 50))
    store.asimilarity_search_with_score.assert_awaited_once_with(
        "예산", k=50, filter={"doc_id": {"$in": ["R006"]}},
    )
    assert hit.text == "첫 줄\n둘째 줄" and hit.score == 0.75
    assert (hit.page_start, hit.page_end) == (2, 3)
    doc.page_content = "[머리말만]"
    with pytest.raises(ValueError, match="본문 누락"):
        asyncio.run(retriever.retrieve("예산"))


def test_metadata_similarity_threshold():
    from src.retrieval.filters import matches

    assert matches("서울시청", "서울시장", 0.75)
    assert not matches("서울시청", "서울시장", 0.8)
    assert matches("서울", "서울시청", 1.0)


def chunk(chunk_id, score=0.0, **values):
    return RetrievedChunk(**{"chunk_id": chunk_id, "doc_id": "R001", "text": f"{chunk_id} 본문",
                             "page_start": 1, "page_end": 1, "score": score, **values})


def parent_child(found, candidate_k=20):
    """found는 child 검색 결과. (child 이름, 점수)이고 이름의 앞 글자가 parent다."""
    children = AsyncMock()
    children.retrieve.return_value = [chunk(name, score) for name, score in found]
    parents = {name: chunk(name, page_start=7, page_end=8, spans=[("\n\n", 7, 0, 3)]) for name in "ABC"}
    parent_of = {f"{name}{number}": parent for name, parent in parents.items() for number in range(1, 4)}
    return ParentChildRetriever(children, parent_of, candidate_k), children


def test_children_of_the_same_parent_become_one_result_with_the_best_score():
    retriever, _ = parent_child([("B2", 0.9), ("A1", 0.8), ("B1", 0.7), ("C3", 0.6), ("A2", 0.5)])
    hits = asyncio.run(retriever.retrieve("예산"))
    assert [(hit.chunk_id, hit.score) for hit in hits] == [("B", 0.9), ("A", 0.8), ("C", 0.6)]


def test_result_is_the_parent_chunk_not_the_child():
    retriever, _ = parent_child([("A1", 0.8)])
    hit, = asyncio.run(retriever.retrieve("예산"))
    assert hit == chunk("A", 0.8, page_start=7, page_end=8, spans=[("\n\n", 7, 0, 3)])


def test_child_search_uses_candidate_k_and_the_result_is_cut_to_top_k():
    retriever, children = parent_child([("A1", 0.9), ("A2", 0.8), ("B1", 0.7), ("C1", 0.6)], candidate_k=12)
    hits = asyncio.run(retriever.retrieve("예산", ["R001"], top_k=2))
    assert [hit.chunk_id for hit in hits] == ["A", "B"]
    children.retrieve.assert_awaited_once_with("예산", ["R001"], 12)


def test_scores_of_one_search_do_not_leak_into_the_next():
    # parent는 서버가 켜져 있는 동안 메모리에서 함께 쓴다
    retriever, children = parent_child([("A1", 0.9)])
    first, = asyncio.run(retriever.retrieve("예산"))
    children.retrieve.return_value = [chunk("A2", 0.3)]
    second, = asyncio.run(retriever.retrieve("기간"))
    assert (first.score, second.score) == (0.9, 0.3)


def test_child_without_a_parent_is_an_error():
    retriever, _ = parent_child([("Z1", 0.9)])
    with pytest.raises(ValueError, match="Z1"):
        asyncio.run(retriever.retrieve("예산"))


@pytest.mark.parametrize("top_k", [0, -1, True])
def test_parent_child_rejects_a_wrong_top_k(top_k):
    retriever, _ = parent_child([("A1", 0.9)])
    with pytest.raises(ValueError, match="top_k"):
        asyncio.run(retriever.retrieve("예산", top_k=top_k))
