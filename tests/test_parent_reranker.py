"""후보 조기 절단, 점수 혼합, 필터/출처 유실, 비정상 모델 출력을 검사한다. 모델/API는 쓰지 않는다."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from src.retrieval.contract import RetrievedChunk
from src.retrieval.parent_reranker import PairScore, ParentRerankingRetriever, expand_parents


def chunk(name, score=0.0, doc="R001"):
    return RetrievedChunk(chunk_id=name, doc_id=doc, text=f"본문 {name}\n다음 줄", page_start=2, page_end=3,
                          score=score, spans=[("", 2, 0, 2), ("\n", 3, 0, 2)])


def test_all_unique_parents_are_scored_before_final_cut_and_dense_is_preserved():
    children = [chunk(f"c{i}", 1 - i / 10) for i in range(7)]
    parents = {c.chunk_id: chunk(f"p{i}") for i, c in enumerate(children)}
    parents["c1"] = parents["c0"]  # 중복 Parent는 한 번만 점수화한다.
    search = AsyncMock()
    search.retrieve.return_value = children
    scorer = AsyncMock()
    scorer.score.return_value = [PairScore(s, 8, 8) for s in [-10, -9, -8, -7, -6, 20]]
    retriever = ParentRerankingRetriever(search, parents, scorer, 40)
    hits, trace = asyncio.run(retriever.retrieve_with_trace("원본 질문", ["R001"], 4))
    search.retrieve.assert_awaited_once_with("원본 질문", ["R001"], 40)
    assert len(scorer.score.call_args.args[1]) == 6
    assert [h.chunk_id for h in hits] == ["p6", "p5", "p4", "p3"]
    assert [h.score for h in hits] == [20, -6, -7, -8]
    assert hits[0].text == parents["c6"].text and hits[0].spans == parents["c6"].spans
    assert (hits[0].page_start, hits[0].page_end) == (2, 3)
    assert trace.parents[0].candidate.dense_score == children[6].score
    assert parents["c6"].score == 0  # 원본 모델 객체를 고치지 않는다.


def test_ties_use_dense_parent_rank_and_empty_filter_never_calls_backend():
    search, scorer = AsyncMock(), AsyncMock()
    children = [chunk("c1", .3), chunk("c2", .9), chunk("c3", .9)]
    mapping = {"c1": chunk("z"), "c2": chunk("b"), "c3": chunk("a")}
    search.retrieve.return_value = children
    scorer.score.return_value = [PairScore(1, 9, 9)] * 3
    retriever = ParentRerankingRetriever(search, mapping, scorer)
    assert [c.chunk.chunk_id for c in expand_parents(children, mapping)] == ["b", "a", "z"]
    assert [h.chunk_id for h in asyncio.run(retriever.retrieve("질문"))] == ["b", "a", "z"]
    search.reset_mock(); scorer.reset_mock()
    assert asyncio.run(retriever.retrieve("질문", [])) == []
    search.retrieve.assert_not_called(); scorer.score.assert_not_called()


def test_missing_mapping_and_nonfinite_or_missing_scores_fail_without_dense_fallback():
    search, scorer = AsyncMock(), AsyncMock()
    search.retrieve.return_value = [chunk("missing", 1)]
    with pytest.raises(ValueError, match="매핑"):
        asyncio.run(ParentRerankingRetriever(search, {}, scorer).retrieve("질문"))
    scorer.score.return_value = []
    with pytest.raises(ValueError, match="개수"):
        asyncio.run(ParentRerankingRetriever(search, {"missing": chunk("p")}, scorer).retrieve("질문"))
    for score in [float("nan"), float("inf"), -float("inf")]:
        with pytest.raises(ValueError, match="유한"):
            PairScore(score, 5, 5)


def test_no_candidates_and_shortfall_do_not_create_evidence():
    search, scorer = AsyncMock(), AsyncMock()
    search.retrieve.return_value = []
    assert asyncio.run(ParentRerankingRetriever(search, {}, scorer).retrieve("질문")) == []
    scorer.score.assert_not_called()
    search.retrieve.return_value = [chunk("c", 1)]
    scorer.score.return_value = [PairScore(-8, 100, 32)]
    hits, trace = asyncio.run(ParentRerankingRetriever(search, {"c": chunk("p")}, scorer).retrieve_with_trace("질문"))
    assert len(hits) == 1 and trace.parents[0].ce.truncated


@pytest.mark.parametrize("top_k", [0, -1, True, 1.5])
def test_invalid_top_k(top_k):
    with pytest.raises(ValueError):
        asyncio.run(ParentRerankingRetriever(AsyncMock(), {}, AsyncMock()).retrieve("q", top_k=top_k))
