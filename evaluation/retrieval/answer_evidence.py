"""저장된 답변(answers.jsonl)의 근거로 유형별 Recall을 계산한다. 모델을 부르지 않는다.

검색 평가(experiment.py)는 단순 사실, 단일 문서, 복수 문서만 잰다. 여기서는 답변을 만들 때 실제로 검색한 청크를 쓰므로
후속 질문도 잴 수 있고, 앞 대화를 반영하는 방법을 넣었을 때 전과 후를 비교할 수 있다.
찾을 근거가 없는 문항(문서에 없음 등)은 뺀다.
"""

from collections.abc import Iterable, Mapping
from types import SimpleNamespace

from .chunk_lookup import ChunkLookup
from .dataset import Case
from .matching import match_results
from .metrics import evidence_recall_at_k


def answer_recall(answers: Iterable[dict], cases: Mapping[str, Case], lookup: ChunkLookup) -> dict[str, tuple[float, int]]:
    """유형 → (문항별 Recall의 평균, 문항 수). 답변에 쓴 청크 전부를 본다. 생성에 실패한 답변도 검색한 만큼 센다."""
    scores: dict[str, list[float]] = {}
    for answer in answers:
        case = cases[answer["qid"]]
        if case.exclusion:
            continue
        hits = [SimpleNamespace(chunk_id=c["chunk_id"], doc_id=c["doc_id"]) for c in answer["contexts"]]
        ranks = match_results(case, hits, lookup).evidence_ranks
        scores.setdefault(case.category, []).append(evidence_recall_at_k(ranks, max(len(hits), 1)))
    return {category: (sum(values) / len(values), len(values)) for category, values in scores.items()}
