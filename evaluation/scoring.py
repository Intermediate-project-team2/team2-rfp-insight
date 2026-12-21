"""Phase 2의 매칭 결과를 질문별로 채점하고 같은 검색 조건·K에서 평균한다."""

from collections.abc import Sequence
from dataclasses import dataclass
from statistics import fmean

from .matching import MatchResult
from .metrics import (
    document_hit_at_k,
    evidence_hit_at_k,
    evidence_recall_at_k,
    evidence_rr_at_k,
)


@dataclass(frozen=True)
class QuestionScore:
    qid: str
    k: int
    evidence_recall: float | None
    evidence_hit: int | None
    evidence_rr: float | None
    document_hit: int | None
    evidence_exclusion: str | None
    document_exclusion: str | None


def score_question(
    qid: str, match: MatchResult, k: int, *, document_fixed: bool = False
) -> QuestionScore:
    """근거는 청크 K개, 문서는 고유 문서 K개 기준이다. 제외된 점수는 None이다."""
    if type(k) is not int or k < 1:
        raise ValueError("k는 양의 정수여야 합니다.")
    ranks = match.evidence_ranks
    evidence_reason = document_reason = None
    if match.review:
        evidence_reason = "인용 위치 검토 필요"
    elif not ranks:
        evidence_reason = "필수 근거 라벨 누락"
    if document_fixed:
        document_reason = "검색 대상 문서 사전 지정"
    elif not match.relevant_doc_ids:
        document_reason = "정답 문서 누락"

    return QuestionScore(
        qid=qid,
        k=k,
        evidence_recall=None if evidence_reason else evidence_recall_at_k(ranks, k),
        evidence_hit=None if evidence_reason else evidence_hit_at_k(ranks, k),
        evidence_rr=None if evidence_reason else evidence_rr_at_k(ranks, k),
        document_hit=None if document_reason else document_hit_at_k(
            match.document_ranks, match.relevant_doc_ids, k
        ),
        evidence_exclusion=evidence_reason,
        document_exclusion=document_reason,
    )


def summarize_scores(scores: Sequence[QuestionScore]) -> dict[str, dict]:
    """질문당 동일 가중치를 부여한다. 제외된 질문은 해당 지표 분모에서만 뺀다."""
    if len({s.k for s in scores}) > 1:
        raise ValueError("K별로 분리해서 집계해야 합니다.")
    if len({s.qid for s in scores}) != len(scores):
        raise ValueError("같은 질문이 중복되었습니다.")

    def average(values):
        valid = [v for v in values if v is not None]
        return {"mean": fmean(valid) if valid else None, "count": len(valid)}

    return {
        "evidence_recall": average(s.evidence_recall for s in scores),
        "evidence_hit_rate": average(s.evidence_hit for s in scores),
        "evidence_mrr": average(s.evidence_rr for s in scores),
        "document_hit_rate": average(s.document_hit for s in scores),
    }
