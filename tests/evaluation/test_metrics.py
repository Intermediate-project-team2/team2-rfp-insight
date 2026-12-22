"""고정된 매칭 결과와 시계로 질문별 채점, 평균 및 검색 시간 통계를 검증한다."""

import pytest

from evaluation.retrieval.matching import MatchResult
from evaluation.retrieval.metrics import (
    document_hit_at_k,
    evidence_hit_at_k,
    evidence_recall_at_k,
    evidence_rr_at_k,
    measure_retrieval,
    summarize_latency,
    summarize_timings,
)
from evaluation.retrieval.scoring import score_question, summarize_scores


def match(*ranks):
    return MatchResult(["A", "B"], {"B"}, {}, dict(zip("abcd", ranks)), {})


@pytest.mark.parametrize("ranks,k,expected", [
    ([1], 5, (1, 1, 1)),
    ([3], 5, (1, 1, 1 / 3)),
    ([3], 2, (0, 0, 0)),
    ([None], 5, (0, 0, 0)),
    ([1, 1, 3, None], 5, (0.75, 1, 1)),
])
def test_evidence(ranks, k, expected):
    score = score_question("Q", match(*ranks), k)
    assert (score.evidence_recall, score.evidence_hit, score.evidence_rr) == expected


def test_unique_document_cutoff():
    assert document_hit_at_k(["A", "A", "B"], {"B"}, 1) == 0
    assert document_hit_at_k(["A", "A", "B"], {"B"}, 2) == 1
    assert document_hit_at_k([], {"B"}, 5) == 0


def test_question_weight_and_exclusions():
    first = score_question("1", match(2, 3, 4, None), 5, document_fixed=True)
    empty = score_question("2", MatchResult([], {"B"}, {}, {"g": None}, {}), 5)
    missing = score_question("3", match(), 5)
    assert first.document_exclusion and missing.evidence_exclusion
    assert summarize_scores([first, empty, missing]) == {
        "evidence_recall": {"mean": 0.375, "count": 2},
        "evidence_hit_rate": {"mean": 0.5, "count": 2},
        "evidence_mrr": {"mean": 0.25, "count": 2},
        "document_hit_rate": {"mean": 0.5, "count": 2},
    }
    result = match(1)
    result.review[0] = "위치 불명"
    pending = score_question("4", result, 5)
    assert pending.evidence_exclusion and pending.document_hit == 1
    assert summarize_scores([pending])["evidence_mrr"] == {"mean": None, "count": 0}
    with pytest.raises(ValueError):
        summarize_scores([first, first])
    with pytest.raises(ValueError):
        summarize_scores([first, score_question("5", match(1), 4)])


@pytest.mark.parametrize("invalid", [0, -1, True, 1.5])
def test_invalid_ranks_and_cutoffs(invalid):
    for metric in (evidence_recall_at_k, evidence_hit_at_k, evidence_rr_at_k):
        with pytest.raises(ValueError):
            metric({"a": invalid}, 5)
        with pytest.raises(ValueError):
            metric({"a": 1}, invalid)
        with pytest.raises(ValueError):
            metric({}, 5)
    with pytest.raises(ValueError):
        document_hit_at_k(["A"], {"A"}, invalid)


@pytest.mark.parametrize("values", [[], [-1], [float("nan")], [float("inf")], [[1]]])
def test_invalid_latency(values):
    with pytest.raises(ValueError):
        summarize_latency(values)


def test_latency_statistics():
    assert summarize_latency([40, 10, 20, 30]) == pytest.approx(
        {"mean_ms": 25, "p50_ms": 25, "p95_ms": 38.5}
    )


def test_request_boundaries_and_errors(monkeypatch):
    clock = iter([0, .001, .003, .005, 1, 2, 3, 4, 5, 6])
    monkeypatch.setattr("evaluation.retrieval.metrics.latency.perf_counter", lambda: next(clock))
    with measure_retrieval("service", 5) as ok:
        with ok.stage("search"):
            pass
    with pytest.raises(TimeoutError):
        with measure_retrieval("service", 5) as failed:
            raise TimeoutError
    with measure_retrieval("document_candidates", 50) as docs:
        pass
    with measure_retrieval("service", 4) as other:
        pass
    assert ok.stages_ms == {"search": 2}
    service, candidates, k4 = summarize_timings([ok, failed, docs, other])
    assert service["success_count"] == service["error_count"] == 1
    assert service["latency"]["mean_ms"] == 5
    assert candidates["purpose"] == "document_candidates" and candidates["k"] == 50
    assert k4["k"] == 4
    assert summarize_timings([failed])[0]["latency"] is None
