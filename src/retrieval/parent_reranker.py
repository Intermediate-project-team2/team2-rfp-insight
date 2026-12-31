"""Child 후보 전체를 Parent로 확장한 뒤 CE로 재정렬한다. 모델 없이 순위 캐시를 재현할 수도 있다."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from src.retrieval.chroma_retriever import _check_top_k
from src.retrieval.contract import RetrievedChunk, Retriever


@dataclass(frozen=True)
class PairScore:
    score: float
    original_tokens: int
    input_tokens: int

    def __post_init__(self):
        if not math.isfinite(self.score):
            raise ValueError("CE 점수는 유한해야 합니다.")
        if not 0 < self.input_tokens <= self.original_tokens:
            raise ValueError("CE 토큰 길이 기록이 잘못되었습니다.")

    @property
    def truncated(self) -> bool:
        return self.original_tokens > self.input_tokens


class ParentScorer(Protocol):
    async def score(self, query: str, texts: Sequence[str]) -> list[PairScore]: ...


@dataclass(frozen=True)
class ParentCandidate:
    chunk: RetrievedChunk
    dense_score: float
    dense_rank: int


@dataclass(frozen=True)
class RankedParent:
    candidate: ParentCandidate
    ce: PairScore
    rank: int


@dataclass(frozen=True)
class RetrievalTrace:
    """요청별 기록. 전체 순위·원래 dense 점수·토큰 길이를 보존하며 본문을 자동 로그하지 않는다.

    child_count는 벡터 검색이 찾은 child 수다. ParentPoolRerankingRetriever는 parent를 받으므로 None이다.
    """

    child_count: int | None
    parents: tuple[RankedParent, ...]


def expand_parents(
    children: Sequence[RetrievedChunk], parent_of: Mapping[str, RetrievedChunk]
) -> list[ParentCandidate]:
    """모든 Child를 확장하고 Parent별 최대 dense 점수로 중복 제거한다. Top-4로 미리 자르지 않는다."""
    found: dict[str, tuple[RetrievedChunk, float, int]] = {}
    for rank, child in enumerate(children, 1):
        if not math.isfinite(child.score):
            raise ValueError("dense 점수는 유한해야 합니다.")
        parent = parent_of.get(child.chunk_id)
        if parent is None or parent.doc_id != child.doc_id:
            raise ValueError(f"Child와 Parent 매핑이 잘못되었습니다: {child.chunk_id}")
        old = found.get(parent.chunk_id)
        if old is None or child.score > old[1]:
            found[parent.chunk_id] = (parent, child.score, rank)
    ordered = sorted(found.values(), key=lambda x: (-x[1], x[2], x[0].chunk_id))
    return [ParentCandidate(parent, score, rank) for rank, (parent, score, _) in enumerate(ordered, 1)]


def rank_parents(candidates: Sequence[ParentCandidate], scores: Sequence[PairScore]) -> list[RankedParent]:
    """raw scalar CE logit 내림차순. 동점은 dense Parent 순위, Parent ID 순으로 푼다."""
    if len(candidates) != len(scores):
        raise ValueError("Parent 후보와 CE 점수 개수가 다릅니다.")
    if len({c.chunk.chunk_id for c in candidates}) != len(candidates):
        raise ValueError("Parent 후보 ID가 중복됩니다.")
    ordered = sorted(zip(candidates, scores), key=lambda p: (-p[1].score, p[0].dense_rank, p[0].chunk.chunk_id))
    return [RankedParent(candidate, score, rank) for rank, (candidate, score) in enumerate(ordered, 1)]


class ParentRerankingRetriever:
    """기존 Retriever 계약을 지킨다. 모델/scorer는 생성 시 주입하고 모든 요청에서 재사용한다."""

    def __init__(
        self, children: Retriever, parent_of: Mapping[str, RetrievedChunk],
        scorer: ParentScorer, candidate_k: int = 40,
    ):
        _check_top_k(candidate_k)
        self._children = children
        self._parent_of = dict(parent_of)
        self._scorer = scorer
        self._candidate_k = candidate_k

    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4,
    ) -> list[RetrievedChunk]:
        hits, _ = await self.retrieve_with_trace(query, doc_ids, top_k)
        return hits

    async def retrieve_with_trace(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4,
    ) -> tuple[list[RetrievedChunk], RetrievalTrace]:
        _check_top_k(top_k)
        if doc_ids == []:
            return [], RetrievalTrace(0, ())
        children = await self._children.retrieve(query, doc_ids, self._candidate_k)
        candidates = expand_parents(children, self._parent_of)
        if not candidates:
            return [], RetrievalTrace(len(children), ())
        scores = await self._scorer.score(query, [c.chunk.text for c in candidates])
        ranked = rank_parents(candidates, scores)
        hits = [p.candidate.chunk.model_copy(update={"score": p.ce.score}) for p in ranked[:top_k]]
        return hits, RetrievalTrace(len(children), tuple(ranked))


class ParentPoolRerankingRetriever:
    """parent를 돌려주는 검색기(HybridRetriever)의 결과를 CE로 다시 줄 세운다. [hybrid]와 [reranking]을 함께 적었을 때 쓴다.

    ParentRerankingRetriever는 child를 받아 parent로 바꾸지만, 여기서는 parents가 이미 parent를 골라 돌려준다.
    그래서 후보를 만드는 부분만 다르고, 점수를 매겨 줄 세우는 것은 같은 rank_parents다.
    pool_k는 CE에 넘길 parent 수다([hybrid] n_parents). CE 점수가 같으면 parents가 돌려준 순서를 따른다.
    retrieve_with_trace의 RetrievalTrace에서 dense_rank와 dense_score는 parents가 돌려준 순위와 점수다.
    """

    def __init__(self, parents: Retriever, scorer: ParentScorer, pool_k: int):
        _check_top_k(pool_k)
        self._parents = parents
        self._scorer = scorer
        self._pool_k = pool_k

    async def retrieve(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4,
    ) -> list[RetrievedChunk]:
        hits, _ = await self.retrieve_with_trace(query, doc_ids, top_k)
        return hits

    async def retrieve_with_trace(
        self, query: str, doc_ids: list[str] | None = None, top_k: int = 4,
    ) -> tuple[list[RetrievedChunk], RetrievalTrace]:
        """retrieve와 같고, CE가 점수를 매긴 parent 전체(top_k로 자르기 전)도 함께 돌려준다."""
        _check_top_k(top_k)
        if doc_ids == []:
            return [], RetrievalTrace(None, ())
        pool = await self._parents.retrieve(query, doc_ids, self._pool_k)
        if not pool:
            return [], RetrievalTrace(None, ())
        candidates = [ParentCandidate(parent, parent.score, rank) for rank, parent in enumerate(pool, 1)]
        scores = await self._scorer.score(query, [c.chunk.text for c in candidates])
        ranked = rank_parents(candidates, scores)
        hits = [p.candidate.chunk.model_copy(update={"score": p.ce.score}) for p in ranked[:top_k]]
        return hits, RetrievalTrace(None, tuple(ranked))
