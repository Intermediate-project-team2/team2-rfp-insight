"""질문별 필수 근거 ID를 최초 완성 순위에 매핑한다. 미검색 근거는 None으로 유지한다."""

from collections.abc import Mapping

EvidenceRanks = Mapping[str, int | None]


def _matched_ranks(evidence_ranks: EvidenceRanks, k: int) -> list[int]:
    if type(k) is not int or k < 1:
        raise ValueError("k는 양의 정수여야 합니다.")
    if not evidence_ranks:
        raise ValueError("필수 근거가 없습니다.")
    ranks = [r for r in evidence_ranks.values() if r is not None]
    if any(type(r) is not int or r < 1 for r in ranks):
        raise ValueError("순위는 양의 정수 또는 None이어야 합니다.")
    return [r for r in ranks if r <= k]


def evidence_recall_at_k(evidence_ranks: EvidenceRanks, k: int) -> float:
    """필수 근거 중 상위 K개 청크에서 확보한 비율을 반환한다."""
    return len(_matched_ranks(evidence_ranks, k)) / len(evidence_ranks)


def evidence_hit_at_k(evidence_ranks: EvidenceRanks, k: int) -> int:
    """필수 근거를 하나 이상 확보했으면 1을 반환한다."""
    return int(bool(_matched_ranks(evidence_ranks, k)))


def evidence_rr_at_k(evidence_ranks: EvidenceRanks, k: int) -> float:
    """첫 근거 완성 순위의 역수를 반환한다. 미검색은 0점이다."""
    ranks = _matched_ranks(evidence_ranks, k)
    return 1 / min(ranks) if ranks else 0.0
