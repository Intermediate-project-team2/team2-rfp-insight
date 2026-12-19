"""Phase 4의 독립 검색 경로, 예외 처리, 기록 재채점 및 샘플 호환성을 검증한다."""

import json
from functools import partial
from pathlib import Path

import pytest

from evaluation.baseline import prepare_sample, search_chroma
from evaluation.dataset import load_legacy
from evaluation.evaluate import evaluate, summarize_file
from src.chunking.recursive import split_documents
from src.embeddings.rfp_demo import DemoEmbeddings
from src.retrieval.contract import RetrievedChunk
from src.utils.rfp_documents import load_documents

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def sample():
    cases = load_legacy(ROOT / "evaluation/rfp_cases.jsonl").baseline
    chunks = split_documents(load_documents(ROOT / "data/processed/rfp_sample.jsonl"))
    lookup = prepare_sample(chunks)
    return cases, chunks, lookup


def test_chroma_sample_and_replay(sample, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from src.vectorstore.memory import build_store

    cases, chunks, lookup = sample
    store = build_store(chunks, DemoEmbeddings())
    out = tmp_path / "run"
    results = evaluate(cases, lookup, partial(search_chroma, store), 4, out)
    overall = {r["scenario"]: r for r in results if r["category"] == "all"}
    assert set(overall) == {"full", "filtered"}
    assert overall["full"]["evidence_mrr"] == .75
    assert overall["filtered"]["evidence_mrr"] == 1
    for row in overall.values():
        assert row["evidence_hit_rate"] == row["document_hit_rate"] == 1
        assert row["service_k"] == 4 and row["document_k"] == 50
    records = out / "per_question.jsonl"
    rows = [json.loads(line) for line in records.read_text().splitlines()]
    assert [r["evidence_ranks"]["G1"] for r in rows if r["scenario"] == "full"] == [2, 1, 2, 1]
    assert all(len(r["service_hits"]) <= 4 for r in rows)
    assert len(rows[0]["document_candidates"]) == 6
    assert rows[0]["service_hits"][0]["chunk_id"] == chunks[3].metadata["chunk_id"]
    for row in rows:
        del row["score"]
    records.write_text("\n".join(map(json.dumps, rows)))
    replay = out / "replay.csv"
    assert summarize_file(records, replay) == results
    assert replay.read_bytes() == (out / "summary.csv").read_bytes()


def test_independent_failures_and_empty_results(sample, tmp_path):
    cases, _, lookup = sample

    def search(question, filters, timing):
        if bool(filters) == (timing.purpose == "service"):
            raise TimeoutError
        return []

    results = evaluate(cases[:1], lookup, search, 5, tmp_path / "run",
                       comparable_qids=[cases[0].qid])
    full, filtered = [r for r in results if r["category"] == "all"]
    assert full["evidence_recall"] == 0 and full["document_hit_rate"] is None
    assert full["document_error_count"] == 1
    assert filtered["document_hit_rate"] == 0 and filtered["evidence_recall"] is None
    assert filtered["service_error_count"] == 1


def test_diagnostic_and_explicit_comparison(sample, tmp_path):
    cases, _, lookup = sample
    cases[1].label.filter_source = "ground_truth"
    cases[1].label.filters = {"doc_id": "A"}
    cases[1].search.filters.clear()
    out = tmp_path / "run"
    results = evaluate(cases[:2], lookup, lambda *_: [], 5, out,
                       comparable_qids=[cases[0].qid])
    overall = {r["scenario"]: r for r in results if r["category"] == "all"}
    assert overall["full"]["questions"] == 2
    assert overall["paired_filtered"]["questions"] == overall["paired_full"]["questions"] == 1
    assert overall["diagnostic"]["document_hit_rate_count"] == 0
    rows = [json.loads(line) for line in (out / "per_question.jsonl").read_text().splitlines()]
    assert rows[2]["filters"] == {} and rows[3]["filters"] == {"doc_id": "A"}


def test_unknown_chunk_aborts(sample, tmp_path):
    cases, _, lookup = sample
    hit = RetrievedChunk(chunk_id="unknown", doc_id="A", text="예산",
                         page_start=1, page_end=1, score=.9)
    with pytest.raises(ValueError, match="원본에 없는"):
        evaluate(cases, lookup, lambda *_: [hit], 5, tmp_path / "run")
