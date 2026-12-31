"""후보 조기 절단, 점수 혼합, 필터/출처 유실, 비정상 모델 출력을 검사한다. 모델/API는 쓰지 않는다."""

import asyncio
from unittest.mock import AsyncMock

import pytest

from src.retrieval.contract import RetrievedChunk
from src.retrieval.parent_reranker import (
    PairScore, ParentPoolRerankingRetriever, ParentRerankingRetriever, RetrievalTrace, expand_parents,
)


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


# --- parent를 돌려주는 검색기(HybridRetriever)의 결과를 CE로 다시 줄 세움 ---


def pool_retriever(pool, scores, pool_k=8):
    search, scorer = AsyncMock(), AsyncMock()
    search.retrieve.return_value = pool
    scorer.score.return_value = [PairScore(s, 8, 8) for s in scores]
    return ParentPoolRerankingRetriever(search, scorer, pool_k), search, scorer


def test_pool_is_asked_for_pool_k_parents_and_all_of_them_are_scored_before_the_cut():
    pool = [chunk(f"p{i}", 1 / (i + 1)) for i in range(6)]
    retriever, search, scorer = pool_retriever(pool, [-3, 5, -1, 9, 0, 7])
    hits = asyncio.run(retriever.retrieve("원본 질문", ["R001"], 4))
    # 검색을 부른 쪽의 top_k(4)가 아니라 pool_k(8)개를 받아 온다
    search.retrieve.assert_awaited_once_with("원본 질문", ["R001"], 8)
    assert scorer.score.call_args.args == ("원본 질문", [p.text for p in pool])
    assert [(h.chunk_id, h.score) for h in hits] == [("p3", 9), ("p5", 7), ("p1", 5), ("p4", 0)]
    assert hits[0].spans == pool[3].spans and (hits[0].page_start, hits[0].page_end) == (2, 3)
    assert pool[3].score == 1 / 4  # 받은 객체를 고치지 않는다


def test_pool_trace_keeps_every_scored_parent_with_its_place_before_the_model():
    """CE에 넘긴 parent 전체가 trace에 남는다. 평가 실행(agent_run)이 이것으로 CE 후보를 기록한다."""
    pool = [chunk(f"p{i}", 1 / (i + 1)) for i in range(6)]
    retriever, _, _ = pool_retriever(pool, [-3, 5, -1, 9, 0, 7])
    hits, trace = asyncio.run(retriever.retrieve_with_trace("질문", ["R001"], 4))
    assert [h.chunk_id for h in hits] == ["p3", "p5", "p1", "p4"]
    # child는 HybridRetriever가 찾아 parent로 바꿔 주므로 여기서는 수를 알 수 없다
    assert trace.child_count is None
    assert [(p.candidate.chunk.chunk_id, p.candidate.dense_rank, p.candidate.dense_score, p.ce.score, p.rank)
            for p in trace.parents] == [
        ("p3", 4, 1 / 4, 9, 1), ("p5", 6, 1 / 6, 7, 2), ("p1", 2, 1 / 2, 5, 3),
        ("p4", 5, 1 / 5, 0, 4), ("p2", 3, 1 / 3, -1, 5), ("p0", 1, 1.0, -3, 6)]


def test_pool_trace_is_empty_when_nothing_is_scored():
    retriever, _, _ = pool_retriever([], [])
    assert asyncio.run(retriever.retrieve_with_trace("질문")) == ([], RetrievalTrace(None, ()))
    assert asyncio.run(retriever.retrieve_with_trace("질문", [])) == ([], RetrievalTrace(None, ()))


def test_pool_ties_follow_the_order_of_the_pool_even_when_its_scores_are_equal():
    """vector_first는 BM25가 붙인 parent의 점수가 모두 0이다. 그래도 받은 순서가 유지된다."""
    retriever, _, _ = pool_retriever([chunk("z", 0.0), chunk("a", 0.0), chunk("m", 0.0)], [1, 1, 1])
    assert [h.chunk_id for h in asyncio.run(retriever.retrieve("질문"))] == ["z", "a", "m"]


def test_pool_with_no_parents_or_an_empty_filter_does_not_call_the_model():
    retriever, search, scorer = pool_retriever([], [])
    assert asyncio.run(retriever.retrieve("질문")) == []
    scorer.score.assert_not_called()
    search.reset_mock()
    assert asyncio.run(retriever.retrieve("질문", [])) == []
    search.retrieve.assert_not_called()


def test_pool_fails_when_the_model_returns_a_different_number_of_scores():
    retriever, _, _ = pool_retriever([chunk("a"), chunk("b")], [1])
    with pytest.raises(ValueError, match="개수"):
        asyncio.run(retriever.retrieve("질문"))


@pytest.mark.parametrize("pool_k", [0, -1])
def test_pool_k_below_one_is_rejected(pool_k):
    with pytest.raises(ValueError):
        ParentPoolRerankingRetriever(AsyncMock(), AsyncMock(), pool_k)
