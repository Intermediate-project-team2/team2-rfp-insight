"""구조 청크 변환, K별 집계와 실패 분류를 외부 API 없이 검증한다."""

import csv
import json
import sys

import pytest

from evaluation.analysis import classify
from evaluation.experiment import SERVICE_K, digest, load_structure, main
from src.retrieval.rfp_search import format_context


def test_structure_input(tmp_path):
    path = tmp_path / "chunks.jsonl"
    chunk = dict(chunk_id="R006#1", doc_id="R006", duplicate_doc_ids=["R075"],
                 method="structure_v2", pages=[1, 2], page_start=1, page_end=2,
                 text="[사업]\n예산", org="기관", biz="사업", spans=[["", 1, 0, 1], ["", 2, 0, 1]])
    path.write_text(json.dumps(chunk))
    chunks, lookup = load_structure(path, digest(path))
    assert lookup.canonical("R075") == "R006"
    assert chunks[0].page_content == chunk["text"]
    assert "p.1-2" in format_context(chunks)
    assert chunks[0].metadata["chunk_id"] == chunk["chunk_id"]
    with pytest.raises(ValueError, match="SHA-256"):
        load_structure(path, "unknown")


def test_failure_review():
    row = dict(service_error=None, document_error=None, review={}, document_fixed=False,
               evidence_ranks={"a": 1, "b": None}, missing_groups=["b"], filters={},
               relevant_doc_ids=["A"], service_doc_ids=["A"], document_ranks=["A"])
    assert classify(row) == "근거 일부 누락"
    assert classify(dict(row, review={"0": "검토"})) == "채점 검토"
    assert classify(dict(row, service_error="TimeoutError")) == "검색 오류"
    assert classify(dict(row, missing_groups=[])) is None


def test_sample_experiment(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    output = tmp_path / "results"
    monkeypatch.setattr(sys, "argv", ["experiment", "--output", str(output)])
    main()
    config = json.loads((output / "config.json").read_text())
    assert config["dimensions"] == 2048 and not config["semantic"]
    assert len((output / "records.jsonl").read_text().splitlines()) == 8 * len(SERVICE_K)
    with (output / "comparison.csv").open(encoding="utf-8-sig") as stream:
        summary = {int(r["k"]): r for r in csv.DictReader(stream)
                   if r["scenario"] == "full" and r["evidence_groups"] == "all"}
    assert set(summary) == set(SERVICE_K)
    assert float(summary[1]["evidence_recall"]) == .5
    assert float(summary[5]["evidence_recall"]) == 1
    assert float(summary[5]["document_hit_at_1"]) == .5
    assert float(summary[5]["document_hit_at_5"]) == 1
    assert len((output / "failures.csv").read_text().splitlines()) == 3
    with pytest.raises(SystemExit):
        main()
