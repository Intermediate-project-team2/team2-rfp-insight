"""Phase 4의 독립 검색 경로, 예외 처리, 기록 재채점 및 구조 청크 검색을 검증한다."""

import asyncio
import json
from unittest.mock import AsyncMock
from functools import partial

import pytest

from evaluation.retrieval.baseline import search_chroma
from evaluation.retrieval.dataset import load_v1
from evaluation.retrieval.evaluate import evaluate, summarize_file
from evaluation.retrieval.experiment import digest, load_structure
from src.embeddings.demo_embeddings import DemoEmbeddings
from src.retrieval.chroma_retriever import ChromaRetriever
from src.retrieval.contract import RetrievedChunk


@pytest.fixture
def sample(structure_path):
    cases = load_v1(structure_path.parents[3] / "evaluation/v1").baseline
    _, chunks, lookup = load_structure(structure_path, digest(structure_path), "structure_v2")
    return cases, chunks, lookup


def test_chroma_sample_and_replay(sample, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from src.vectorstore.memory import build_store

    cases, chunks, lookup = sample
    store = build_store(chunks, DemoEmbeddings())
    out = tmp_path / "run"
    docs = {c.metadata["doc_id"]: c.metadata for c in chunks}
    search = partial(search_chroma, ChromaRetriever(store, lookup.aliases), documents=docs, threshold=0.75)
    results = asyncio.run(evaluate(cases, lookup, search, 4, out))
    overall = {r["scenario"]: r for r in results if r["category"] == "all"}
    assert set(overall) == {"full", "filtered"}
    assert overall["full"]["evidence_mrr"] == .75
    assert overall["filtered"]["evidence_mrr"] == 1
    for row in overall.values():
        assert row["evidence_hit_rate"] == row["document_hit_rate"] == 1
        assert row["service_k"] == 4 and row["document_k"] == 50
    records = out / "per_question.jsonl"
    rows = [json.loads(line) for line in records.read_text().splitlines()]
    assert [r["evidence_ranks"]["G1"] for r in rows if r["scenario"] == "full"] == [1, 2]
    assert all(len(r["service_hits"]) <= 4 for r in rows)
    assert len(rows[0]["document_candidates"]) == 2
    assert rows[0]["service_hits"][0]["chunk_id"] == chunks[0].metadata["chunk_id"]
    assert set(rows[0]["service_hits"][0]) == {"rank", "chunk_id", "doc_id", "page_start", "page_end", "score"}
    for row in rows:
        del row["score"]
    records.write_text("\n".join(map(json.dumps, rows)))
    replay = out / "replay.csv"
    assert summarize_file(records, replay) == results
    assert replay.read_bytes() == (out / "summary.csv").read_bytes()


def test_independent_failures_and_empty_results(sample, tmp_path):
    cases, _, lookup = sample

    async def search(question, filters, timing):
        if bool(filters) == (timing.purpose == "service"):
            raise TimeoutError
        return []

    results = asyncio.run(evaluate(cases[:1], lookup, search, 5, tmp_path / "run",
                       comparable_qids=[cases[0].qid]))
    full, filtered = [r for r in results if r["category"] == "all"]
    assert full["evidence_recall"] == 0 and full["document_hit_rate"] is None
    assert full["document_error_count"] == 1
    assert filtered["document_hit_rate"] == 0 and filtered["evidence_recall"] is None
    assert filtered["service_error_count"] == 1


def test_document_ranking_can_be_skipped(sample, tmp_path):
    """문서 후보 50개를 찾지 않고 근거 점수만 낸다. 저장한 기록을 다시 채점해도 문서 점수는 비어 있다."""
    cases, chunks, lookup = sample
    hit = RetrievedChunk(chunk_id="A#0000", doc_id="A", text="사업 예산 100원", page_start=1, page_end=1, score=.9)
    purposes = []

    async def search(question, filters, timing):
        purposes.append(timing.purpose)
        return [hit]

    out = tmp_path / "run"
    results = asyncio.run(evaluate(cases[:1], lookup, search, 4, out, rank_documents=False))
    assert set(purposes) == {"service"}
    for row in results:
        assert row["evidence_recall"] == 1
        assert row["document_hit_rate"] is None and row["document_hit_rate_count"] == 0
        assert row["document_success_count"] == row["document_error_count"] == 0
    rows = [json.loads(line) for line in (out / "per_question.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {r["score"]["document_exclusion"] for r in rows} == {"문서 순위 미측정"}
    assert summarize_file(out / "per_question.jsonl", out / "replay.csv") == results


def test_diagnostic_and_explicit_comparison(sample, tmp_path):
    cases, _, lookup = sample
    cases[1].label.filter_source = "ground_truth"
    cases[1].label.filters = {"doc_id": "A"}
    cases[1].search.filters.clear()
    out = tmp_path / "run"
    results = asyncio.run(evaluate(cases[:2], lookup, AsyncMock(return_value=[]), 5, out,
                       comparable_qids=[cases[0].qid]))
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
        asyncio.run(evaluate(cases, lookup, AsyncMock(return_value=[hit]), 5, tmp_path / "run"))


def test_evaluation_resolves_duplicate_doc_id(sample):
    from evaluation.retrieval.metrics.latency import RequestTiming
    from src.vectorstore.memory import build_store

    _, chunks, _ = sample
    docs = {c.metadata["doc_id"]: c.metadata for c in chunks}
    retriever = ChromaRetriever(build_store(chunks, DemoEmbeddings()), {"alias": "B"})
    timing = RequestTiming("service", 4)
    hits = asyncio.run(search_chroma(
        retriever, "사업 예산 100원", {"doc_id": "alias"}, timing,
        documents=docs, threshold=0.75,
    ))
    assert [(h.doc_id, h.text) for h in hits] == [("B", "사업 예산 200원")]
    assert set(timing.stages_ms) == {"filter", "embedding_and_search", "formatting"}
