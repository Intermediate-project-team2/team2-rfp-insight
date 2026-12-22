"""질문별 검색 기록으로 근거 개수별 통계와 검토할 실패 사례를 만든다."""

import csv
from collections import defaultdict
from statistics import fmean

from .evaluate import rescore
from .metrics import document_hit_at_k, summarize_latency
from .scoring import summarize_scores

DOCUMENT_K = (1, 3, 5)


def write_csv(path, rows, fields):
    with path.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def classify(row):
    """관측 가능한 증상만 자동 분류한다. 원인은 원문과 검색 기록 대조 후 확정한다."""
    if row["service_error"] or row["document_error"]:
        return "검색 오류"
    if row.get("evaluation_mode") == "no_answer":
        return None
    if row["review"] or not row["evidence_ranks"]:
        return "채점 검토"
    if not row["missing_groups"]:
        return None
    if row["filters"] and not row["service_hits"]:
        return "필터 검토"
    if not row["document_fixed"] and not set(row["document_ranks"][:5]).intersection(
        row["relevant_doc_ids"]
    ):
        return "정답 문서 미검색@5"
    if not set(row["service_doc_ids"]).intersection(row["relevant_doc_ids"]):
        return "서비스 K 내 정답 문서 누락"
    return "근거 일부 누락" if any(row["evidence_ranks"].values()) else "문서 내 근거 미검색"


def analyze(rows, directory):
    groups = defaultdict(list)
    failures = []
    for row in rows:
        kind = "multi" if len(row["evidence_ranks"]) > 1 else "single"
        for subset in ("all", kind):
            groups[row["scenario"], row["k"], subset].append(row)
        reason = classify(row)
        if reason:
            failures.append(dict(qid=row["qid"], scenario=row["scenario"], k=row["k"],
                                 symptom=reason, missing="|".join(row["missing_groups"] or []),
                                 cause="", next_action=""))
    summaries = []
    for (scenario, k, subset), items in groups.items():
        summary = dict(scenario=scenario, k=k, evidence_groups=subset, questions=len(items))
        quality = summarize_scores([rescore(r) for r in items])
        for name in ("evidence_recall", "evidence_hit_rate", "evidence_mrr"):
            summary[name] = quality[name]["mean"]
        summary["evidence_count"] = quality["evidence_recall"]["count"]
        docs = [
            r for r in items
            if r["relevant_doc_ids"] and not r["document_error"] and not r["document_fixed"]
        ]
        summary["document_count"] = len(docs)
        for cutoff in DOCUMENT_K:
            summary[f"document_hit_at_{cutoff}"] = fmean(
                document_hit_at_k(r["document_ranks"], set(r["relevant_doc_ids"]), cutoff)
                for r in docs
            ) if docs else None
        times = [r["service_time"]["elapsed_ms"] for r in items if not r["service_error"]]
        summary["service_errors"] = len(items) - len(times)
        summary["document_errors"] = sum(bool(r["document_error"]) for r in items)
        stats = summarize_latency(times) if times else {}
        for name in ("mean_ms", "p50_ms", "p95_ms"):
            summary[name] = stats.get(name)
        tokens = [r["context_tokens"] for r in items if r["context_tokens"] is not None]
        summary["mean_context_tokens"] = fmean(tokens) if tokens else None
        summaries.append(summary)
    write_csv(directory / "comparison.csv", summaries, summaries[0].keys())
    write_csv(directory / "failures.csv", failures,
              ["qid", "scenario", "k", "symptom", "missing", "cause", "next_action"])
