"""검색과 정답 판정을 분리해 질문별 기록을 저장하고 검색 없이 다시 채점한다."""

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import asdict, replace
from pathlib import Path

from evaluation.question_sets import search_query
from .matching import MatchResult, match_results
from .metrics import measure_retrieval, summarize_timings
from .metrics.latency import RequestTiming
from .scoring import score_question, summarize_scores

DOCUMENT_CANDIDATES = 50


def _conditions(case):
    yield "full", {}, None
    if case.label.filter_source == "ground_truth":
        yield "diagnostic", case.label.filters, "ground_truth"
    elif case.search.filters:
        yield "filtered", case.search.filters, case.label.filter_source


def _request(search, question, filters, purpose, k):
    try:
        with measure_retrieval(purpose, k) as timing:
            hits = search(question, filters, timing)
    except (KeyError, TypeError, ValueError):
        # 청크 필드 누락, 스키마 오류, 잘못된 검색 조건은 실험 자체의 오류다.
        raise
    except Exception as exc:
        # 검색 요청만 실패로 기록한다. 이후 원본 연결·매칭 오류는 실행을 중단한다.
        return [], asdict(timing), type(exc).__name__
    return hits, asdict(timing), None


def _sources(hits):
    return [dict(rank=i, **hit.model_dump(exclude={"text"}))
            for i, hit in enumerate(hits, 1)]


def rescore(row):
    """저장된 순위에서 품질 점수를 복원한다. 실패한 요청의 지표만 제외한다."""
    match = MatchResult(
        document_ranks=row["document_ranks"],
        relevant_doc_ids=set(row["relevant_doc_ids"]),
        citation_ranks={int(i): r for i, r in row["citation_ranks"].items()},
        evidence_ranks=row["evidence_ranks"],
        review={int(i): reason for i, reason in row["review"].items()},
    )
    score = score_question(row["qid"], match, row["k"], document_fixed=row["document_fixed"])
    if row.get("evaluation_mode") == "no_answer":
        score = replace(score, evidence_exclusion="원문에 정답 근거가 없는 문항",
                        document_exclusion="원문에 정답 문서가 없는 문항")
    if row["service_error"]:
        score = replace(score, evidence_recall=None, evidence_hit=None, evidence_rr=None,
                        evidence_exclusion="서비스 검색 오류")
    if row["document_error"]:
        score = replace(score, document_hit=None, document_exclusion="문서 후보 검색 오류")
    return score


def _evaluate_case(case, lookup, search, k, scenario, filters, source):
    query = search_query(case.search.question, case.search.history)
    hits, service_time, service_error = _request(
        search, query, filters, "service", k)
    match = match_results(case, hits, lookup)
    fixed = "doc_id" in filters
    candidates, doc_time, doc_error = [], None, None
    if not fixed:
        candidates, doc_time, doc_error = _request(
            search, query, filters, "document_candidates", DOCUMENT_CANDIDATES)
    documents = list(dict.fromkeys(lookup.resolve(hit).doc_id for hit in candidates))
    prefix = case.qid.partition("-")[0]
    row = dict(
        qid=case.qid, category=case.category, scenario=scenario, k=k,
        question_set=prefix if prefix in {"V0", "V1"} else "legacy",
        evaluation_mode=case.label.evaluation_mode,
        filters=filters, filter_source=source, document_fixed=fixed,
        service_hits=_sources(hits), document_candidates=_sources(candidates),
        document_ranks=documents, relevant_doc_ids=sorted(match.relevant_doc_ids),
        citation_ranks=match.citation_ranks, evidence_ranks=match.evidence_ranks,
        missing_groups=None if service_error else match.missing_groups, review=match.review,
        service_error=service_error, document_error=doc_error,
        service_time=service_time, document_time=doc_time,
    )
    row["score"] = asdict(rescore(row))
    return row


def _summary(group, rows):
    scenario, category, k = group
    result = dict(scenario=scenario, category=category, k=k, questions=len(rows))
    for name, stats in summarize_scores([rescore(row) for row in rows]).items():
        result[name] = stats["mean"]
        result[name + "_count"] = stats["count"]
    for key in ("service", "document"):
        timings = [RequestTiming(**r[key + "_time"]) for r in rows if r[key + "_time"]]
        stats = summarize_timings(timings)
        info = stats[0] if stats else {}
        result[key + "_k"] = info.get("k")
        for field in ("success_count", "error_count"):
            result[key + "_" + field] = info.get(field, 0)
        for field in ("mean_ms", "p50_ms", "p95_ms"):
            result[key + "_" + field] = (info.get("latency") or {}).get(field)
    return result


def summarize_file(path, output):
    """동일 조건·유형·K별 및 전체 유형의 CSV를 생성한다. 저장된 점수는 사용하지 않는다."""
    groups = defaultdict(list)
    with Path(path).open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream if line.strip()]
    if not rows:
        raise ValueError("평가 기록이 비어 있습니다.")
    if len({row.get("question_set", "legacy") for row in rows}) > 1:
        raise ValueError("서로 다른 질문셋의 검색 기록은 별도로 집계해야 합니다.")
    # 직접 비교 시 양쪽 검색이 모두 성공한 동일 문항만 사용한다.
    fixed_qids = {row["qid"] for row in rows if row["document_fixed"]}
    pairs = defaultdict(set)
    for row in rows:
        if (row["comparable"] and not row["service_error"] and not row["document_error"]
                and not row["review"]):
            pairs[row["qid"], row["k"]].add(row["scenario"])
    for row in rows:
        scenario, k = row["scenario"], row["k"]
        for category in ("all", row["category"]):
            groups[scenario, category, k].append(row)
            if pairs[row["qid"], k] == {"full", "filtered"}:
                # 특정 문서를 지정한 검색과 비교할 때 양쪽 모두 문서 점수를 생략한다.
                groups["paired_" + scenario, category, k].append(
                    dict(row, document_fixed=True) if row["qid"] in fixed_qids else row
                )
    summaries = [_summary(group, items) for group, items in groups.items()]
    with Path(output).open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=summaries[0].keys())
        writer.writeheader()
        writer.writerows(summaries)
    return summaries


def evaluate(cases, lookup, search, k, output, *, comparable_qids=()):
    """search(question, filters, timing)은 검색 순서대로 RetrievedChunk 목록을 반환한다."""
    if type(k) is not int or not 1 <= k <= DOCUMENT_CANDIDATES:
        raise ValueError("평가 K는 1~50 사이의 정수여야 합니다.")
    cases = list(cases)
    if not cases or len({c.qid for c in cases}) != len(cases):
        raise ValueError("평가 질문이 없거나 qid가 중복되었습니다.")
    comparable = set(comparable_qids)
    if comparable - {c.qid for c in cases if c.search.filters}:
        raise ValueError("직접 비교 문항은 허용 필터가 있는 평가 문항이어야 합니다.")
    directory = Path(output)
    directory.mkdir(parents=True, exist_ok=False)
    records = directory / "per_question.jsonl"
    with records.open("x", encoding="utf-8") as stream:
        for case in cases:
            for condition in _conditions(case):
                row = _evaluate_case(case, lookup, search, k, *condition)
                row["comparable"] = case.qid in comparable
                stream.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
    return summarize_file(records, directory / "summary.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="검색 기록을 재채점해 새 CSV에 저장")
    parser.add_argument("records", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summarize_file(args.records, args.output)
