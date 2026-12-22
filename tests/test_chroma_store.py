import asyncio
from unittest.mock import AsyncMock

import pytest
from langchain_core.documents import Document

from src.embeddings.demo_embeddings import DemoEmbeddings
from src.retrieval.chroma_retriever import ChromaRetriever
from src.retrieval.context import format_context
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
