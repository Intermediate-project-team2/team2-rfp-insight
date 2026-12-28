"""평가 실행 기록(agent_records.jsonl)의 요약. 임시 구조 청크와 V1 라벨(conftest.py)로 외부 API 없이 검증한다.

conftest.py의 라벨에서 V1-F-01의 정답 근거는 A#0000, V1-F-02의 정답 근거는 B#0000이다.
"""

import dataclasses
import json

import pytest

from evaluation.agent_metrics import format_summary, quoted_in_metadata, searched_chunks, summarize, write_summary
from evaluation.retrieval.chunk_lookup import ChunkLookup
from evaluation.retrieval.dataset import load_v1
from evaluation.generation.files import load_questions
from src.chunking.embedding_input import read_chunks
from src.config import load_settings


def hit(chunk_id: str, score: float = 0.5) -> dict:
    return {"chunk_id": chunk_id, "doc_id": chunk_id.split("#")[0], "page_start": 1, "page_end": 1, "score": score}


def record(qid: str, category: str, *, searches=(), citations=(), tools=(), llm_calls=None, error_kind=None,
           expected_behavior="answer", rejected=(), metadata=()) -> dict:
    return {
        "qid": qid, "category": category, "expected_behavior": expected_behavior,
        "result_type": None if error_kind else "answer", "error_kind": error_kind, "error": None,
        "latency_sec": 2.0,
        "llm_calls": llm_calls if llm_calls is not None else [
            {"node": "agent", "input_tokens": 100, "output_tokens": 10},
            {"node": "answer", "input_tokens": 300, "output_tokens": 40},
        ],
        "tool_calls": [{"name": name, "args": {}, "status": "ok"} for name in tools],
        "searches": [{"turn": turn, "query": "q", "doc_ids": None, "top_k": 4, "latency_sec": 0.1, "hits": list(hits)}
                     for turn, hits in enumerate(searches, start=1)],
        "metadata": list(metadata),
        "citations": list(citations),
        "rejected_drafts": [{"reason": "도구 결과에 없는 출처를 인용했습니다", "content": "버린 답변", "source_ids": ["X#0001"],
                             "kind": kind} for kind in rejected],
    }


def citation(doc_id: str, page: int | None, quote: str | None = "인용") -> dict:
    return {"number": 1, "doc_id": doc_id, "title": "사업", "page": page, "quote": quote}


def budget(doc_id: str, krw: int) -> dict:
    return {"doc_id": doc_id, "budget_krw": krw, "duration_text": None}


RECORDS = [
    # 정답 근거 A#0000을 두 번째 검색에서 찾고, 맞는 문서와 쪽을 인용했다.
    record("V1-F-01", "simple_fact", tools=["select_rfp_with_metadata", "retrieve_with_query_and_doc_ids",
                                             "retrieve_with_query_and_doc_ids"],
           searches=[[hit("B#0000")], [hit("A#0000"), hit("B#0000")]], citations=[citation("A", 1)]),
    # 정답 근거 B#0000을 찾지 못했고, 다른 문서를 quote 없이 인용했다.
    # 한 번 다시 써서 저장됐다.
    record("V1-F-02", "simple_fact", tools=["retrieve_with_query_and_doc_ids"], searches=[[hit("A#0000")]],
           citations=[citation("A", 1, None)], rejected=["unknown_source"]),
    # 반복 한도에 걸려 답하지 못했다.
    record("V1-S-01", "single_document", tools=["retrieve_with_query_and_doc_ids"] * 12,
           searches=[[hit("A#0000")]] * 12, error_kind="recursion_limit"),
    # 문서에 없는 질문에 출처를 붙여 답했다.
    record("V1-N-01", "not_in_document", expected_behavior="no_answer", citations=[citation("A", 1)],
           llm_calls=[{"node": "agent", "input_tokens": None, "output_tokens": None}]),
]


def test_summary_counts_efficiency_citations_and_retrieval(structure_path):
    v1_dir = structure_path.parents[3] / "evaluation/v1"
    questions = load_questions(v1_dir / "v1_questions_50.json")
    lookup = ChunkLookup(read_chunks(structure_path))
    judgments = {"V1-F-01": {"success": False}, "V1-F-02": {"success": False}, "V1-N-01": {"success": True}}

    summary = summarize(RECORDS, questions, aliases=lookup.aliases, dataset=load_v1(v1_dir), lookup=lookup,
                        judgments=judgments)

    overall = summary["overall"]
    assert overall["questions"] == 4
    assert overall["answered"] == 3
    assert overall["errors"] == {"recursion_limit": 1}
    assert overall["tool_calls"] == {"count": 4, "mean": 4.0, "median": 2.0, "max": 12, "total": 16}
    assert overall["tool_calls_by_name"]["retrieve_with_query_and_doc_ids"] == 15
    assert overall["llm_calls_by_node"]["answer"] == {"calls": 3, "input_tokens": 900, "output_tokens": 120}
    # 토큰 수를 모르는 문항은 분포에서 뺀다.
    assert overall["input_tokens"]["count"] == 3
    assert overall["answer_rewrites"] == {
        "questions_rewritten": {"rate": 0.25, "count": 1, "of": 4}, "recovered": 1, "failed": 0,
        "rejected_drafts": 1, "rejected_by_kind": {"unknown_source": 1}}

    citations = summary["by_category"]["simple_fact"]["citations"]
    assert citations["answers_with_citation"] == {"rate": 1.0, "count": 2, "of": 2}
    assert citations["citations_with_quote"]["rate"] == 0.5
    assert citations["citation_doc_in_evidence"] == {"rate": 0.5, "count": 1, "of": 2}
    # 공고가 틀린 F-02의 출처는 쪽을 대조하지 않는다.
    assert citations["citation_page_in_evidence"] == {"rate": 1.0, "count": 1, "of": 1}
    assert summary["by_category"]["not_in_document"]["citations"]["no_answer_citations"]["mean"] == 1

    retrieval = summary["by_category"]["simple_fact"]["retrieval"]
    assert retrieval["scored"] == 2
    assert retrieval["evidence_recall"] == {"mean": 0.5, "count": 2}
    assert retrieval["searched_chunks"]["max"] == 2
    # F-01은 두 번째 검색에서야 근거를 찾았으므로 첫 검색만의 재현율은 0이다.
    assert retrieval["first_search_recall"] == {"mean": 0.0, "count": 2}
    assert retrieval["first_searched_chunks"]["max"] == 1
    # 실패한 두 문항 중 F-01은 근거를 찾고도 실패(생성 쪽), F-02는 근거를 못 찾고 실패(검색 쪽)했다.
    assert summary["by_category"]["simple_fact"]["failure_causes"] == {
        "failed": 2, "failed_with_evidence": 1, "failed_without_evidence": 1}


def test_first_search_includes_every_search_called_together():
    row = record("V1-F-01", "simple_fact", searches=[[hit("A#0000")], [hit("B#0000")], [hit("C#0000")]])
    row["searches"][1]["turn"] = 1

    assert [h["chunk_id"] for h in searched_chunks(row, first_only=True)] == ["A#0000", "B#0000"]
    assert len(searched_chunks(row)) == 3
    assert searched_chunks(record("V1-F-01", "simple_fact"), first_only=True) == []


def test_page_is_checked_only_when_every_evidence_page_of_the_document_is_known(structure_path):
    questions = load_questions(structure_path.parents[3] / "evaluation/v1/v1_questions_50.json")
    [known] = questions["V1-F-01"].evidence
    rows = [record("V1-F-01", "simple_fact", citations=[citation("A", 9)])]

    def page_ratio(evidence: list[dict]) -> dict:
        question = dataclasses.replace(questions["V1-F-01"], evidence=evidence)
        return summarize(rows, {"V1-F-01": question})["overall"]["citations"]["citation_page_in_evidence"]

    assert page_ratio([known]) == {"rate": 0.0, "count": 0, "of": 1}
    assert page_ratio([{**known, "page": None}]) == {"rate": None, "count": 0, "of": 0}
    assert page_ratio([known, {**known, "page": None}])["of"] == 0


def test_questions_answered_without_search_are_counted_apart(structure_path):
    v1_dir = structure_path.parents[3] / "evaluation/v1"
    lookup = ChunkLookup(read_chunks(structure_path))
    rows = [
        record("V1-F-01", "simple_fact", tools=["select_rfp_with_metadata"]),
        record("V1-F-02", "simple_fact", tools=["retrieve_with_query_and_doc_ids"], searches=[[hit("B#0000")]]),
    ]
    summary = summarize(rows, load_questions(v1_dir / "v1_questions_50.json"), dataset=load_v1(v1_dir), lookup=lookup,
                        judgments={"V1-F-01": {"success": False}, "V1-F-02": {"success": False}})["overall"]

    retrieval = summary["retrieval"]
    assert (retrieval["scored"], retrieval["not_searched"]) == (1, 1)
    assert retrieval["evidence_recall"] == retrieval["first_search_recall"] == {"mean": 1.0, "count": 1}
    assert retrieval["evidence_found"] == {"mean": 0.5, "count": 2}
    assert summary["failure_causes"] == {"failed": 2, "failed_without_search": 1, "failed_with_evidence": 1}


def test_evidence_found_in_metadata_counts_as_found(structure_path):
    v1_dir = structure_path.parents[3] / "evaluation/v1"
    lookup = ChunkLookup(read_chunks(structure_path))
    rows = [
        # 정답 근거 "사업 예산 100원"(A)을 metadata에서만 받았다.
        record("V1-F-01", "simple_fact", metadata=[budget("A", 100)]),
        # 정답 근거는 B의 200원이다. 다른 공고의 같은 금액은 근거가 아니다.
        record("V1-F-02", "simple_fact", searches=[[hit("A#0000")]], metadata=[budget("A", 200), budget("B", 999)]),
    ]
    summary = summarize(rows, load_questions(v1_dir / "v1_questions_50.json"), dataset=load_v1(v1_dir), lookup=lookup,
                        judgments={"V1-F-01": {"success": False}, "V1-F-02": {"success": False}})["overall"]

    assert summary["retrieval"]["evidence_found"] == {"mean": 0.5, "count": 2}
    # 검색 지표에는 metadata에서 찾은 것을 섞지 않는다.
    assert summary["retrieval"]["evidence_recall"] == {"mean": 0.0, "count": 1}
    assert summary["failure_causes"] == {"failed": 2, "failed_with_evidence": 1, "failed_without_evidence": 1}


@pytest.mark.parametrize(("quote", "krw", "duration", "same"), [
    ("사업예산 : 77,241,000원 이내 (VAT포함)", 77_241_000, None, True),
    ("계\n금 773,801천원", 773_801_000, None, True),
    ("사 업 비 : 210백만원(부가세 포함)", 210_000_000, None, True),
    ("사업금액 : 일금 일억구천오백삼만원정(￦195,030,000, VAT포함)", 195_030_000, None, True),
    ("사업 기간 : 계약일로부터 6개월", None, "계약일로부터 6개월", True),
    # 총예산이 아닌 부분 금액, 사업기간이 아닌 다른 기간, 값이 없는 metadata
    ("1차년도 : 금200,000,000원 이내", 400_000_000, None, False),
    ("하자유지보수기간: 사업을 종료한 날부터 1년", 100_000_000, "계약체결일로부터 90일", False),
    ("사업기간은 협의한다", None, None, False),
])
def test_quote_is_compared_with_metadata_values(quote, krw, duration, same):
    assert quoted_in_metadata(quote, {"doc_id": "A", "budget_krw": krw, "duration_text": duration}) is same


def test_records_written_before_rewrites_were_recorded_count_as_not_rewritten(structure_path):
    questions = load_questions(structure_path.parents[3] / "evaluation/v1/v1_questions_50.json")
    old = [{key: value for key, value in row.items() if key != "rejected_drafts"} for row in RECORDS]

    assert summarize(old, questions)["overall"]["answer_rewrites"]["questions_rewritten"]["count"] == 0


def test_summary_without_labels_leaves_retrieval_empty(structure_path):
    questions = load_questions(structure_path.parents[3] / "evaluation/v1/v1_questions_50.json")

    summary = summarize(RECORDS, questions)

    assert summary["overall"]["retrieval"] is None
    assert summary["overall"]["failure_causes"] is None


def test_write_summary_keeps_only_numbers(structure_path, tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    (run_dir / "agent_records.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in RECORDS),
                                                 encoding="utf-8")
    (run_dir / "run_info.json").write_text(json.dumps({
        "run_id": "01-baseline", "created_at": "2026-12-27T10:00:00", "question_set": "V1",
        "context_mode": "retrieved", "changed": ""}), encoding="utf-8")

    written = write_summary(run_dir, load_settings())

    text = (run_dir / "agent_summary.json").read_text(encoding="utf-8")
    assert json.loads(text) == written
    assert written["overall"]["retrieval"]["scored"] == 2
    assert written["question_set"] == "V1"
    # 질문, 인용문, 검색어는 요약에 없다.
    for content in ("인용", "사업 예산", '"q"', "버린 답변", "X#0001"):
        assert content not in text


def test_format_summary_shows_one_line_per_category(structure_path):
    questions = load_questions(structure_path.parents[3] / "evaluation/v1/v1_questions_50.json")

    lines = format_summary(summarize(RECORDS, questions)).splitlines()

    assert [line.split(" | ")[0] for line in lines[1:]] == ["단순 사실", "문서 1개", "문서에 없음", "전체"]
    assert lines[0].split(" | ")[1:4] == ["문항", "오류", "다시 씀"]
    assert lines[-1].split(" | ")[1:4] == ["4", "1", "1"]
