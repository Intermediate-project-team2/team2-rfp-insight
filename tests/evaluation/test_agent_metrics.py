"""평가 실행 기록(agent_records.jsonl)의 요약. 임시 구조 청크와 V1 라벨(conftest.py)로 외부 API 없이 검증한다.

conftest.py의 라벨에서 V1-F-01의 정답 근거는 A#0000, V1-F-02의 정답 근거는 B#0000이다.
"""

import dataclasses
import json

import pytest

from evaluation import runs
from evaluation.agent.agent_metrics import format_summary, quoted_in_metadata, searched_chunks, summarize, write_summary
from evaluation.retrieval.chunk_lookup import ChunkLookup
from evaluation.retrieval.dataset import load_v1
from evaluation.retrieval.experiment import digest
from evaluation.generation.files import load_questions
from evaluation.generation.schema import EvalInputError, Question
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


def test_cited_page_must_be_the_evidence_page_wherever_it_is_in_the_chunk(structure_path):
    questions = load_questions(structure_path.parents[3] / "evaluation/v1/v1_questions_50.json")
    [known] = questions["V1-F-01"].evidence
    question = dataclasses.replace(questions["V1-F-01"], evidence=[{**known, "page": 6}])
    # 3~7쪽 chunk를 검색했다. 인용한 쪽이 chunk의 시작 쪽이든 아니든 정답 근거의 쪽(6)과 같아야 맞다.
    searched = [[{**hit("A#0000"), "page_start": 3, "page_end": 7}]]

    def page_ratio(page: int) -> dict:
        rows = [record("V1-F-01", "simple_fact", searches=searched, citations=[citation("A", page)])]
        return summarize(rows, {"V1-F-01": question})["overall"]["citations"]["citation_page_in_evidence"]

    assert page_ratio(3) == {"rate": 0.0, "count": 0, "of": 1}
    assert page_ratio(5) == {"rate": 0.0, "count": 0, "of": 1}
    assert page_ratio(6) == {"rate": 1.0, "count": 1, "of": 1}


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


def write_run(run_dir, structure_sha256: str, parent_child: dict | None = None) -> None:
    run_dir.mkdir()
    (run_dir / "agent_records.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in RECORDS),
                                                 encoding="utf-8")
    (run_dir / "run_info.json").write_text(json.dumps({
        "run_id": "01-baseline", "created_at": "2026-12-27T10:00:00", "question_set": "V1",
        "context_mode": "retrieved", "changed": "",
        "retrieval": {"structure_sha256": structure_sha256, "parent_child": parent_child}}), encoding="utf-8")


def test_write_summary_stops_when_chunk_file_differs_from_the_run(structure_path, tmp_path):
    # chunk_id는 청크 파일마다 같은 값을 다시 쓰므로, 다른 파일로 대조하면 오류 없이 틀린 검색 지표가 나온다.
    run_dir = tmp_path / "run"
    write_run(run_dir, "0" * 64)

    with pytest.raises(EvalInputError, match="청크 파일이 실험 01-baseline을\\(를\\) 실행할 때의 청크 파일과 다릅니다"):
        write_summary(run_dir, load_settings())

    assert not (run_dir / "agent_summary.json").exists()


def test_write_summary_accepts_the_chunk_file_of_the_run(structure_path, tmp_path):
    run_dir = tmp_path / "run"
    write_run(run_dir, digest(structure_path))

    assert write_summary(run_dir, load_settings())["overall"]["retrieval"]["scored"] == 2


def test_parent_child_results_are_compared_with_the_parent_file(parent_child, structure_path, tmp_path):
    # 검색 기록의 chunk_id는 parent의 것이라 [chunking] path의 child 파일에는 없다. structure_sha256은 child 파일의 해시다.
    run_dir = tmp_path / "run"
    write_run(run_dir, digest(structure_path), runs.parent_child_record(load_settings()))

    written = write_summary(run_dir, load_settings())

    assert written["by_category"]["simple_fact"]["retrieval"]["evidence_recall"] == {"mean": 0.5, "count": 2}


def test_write_summary_stops_when_parent_file_differs_from_the_run(parent_child, structure_path, tmp_path):
    # child 파일은 실행할 때와 같고 parent 파일만 다르다.
    run_dir = tmp_path / "run"
    write_run(run_dir, digest(structure_path), {"parent_sha256": "0" * 64})

    with pytest.raises(EvalInputError, match="retrieval.parent_child.parent_sha256"):
        write_summary(run_dir, load_settings())

    assert not (run_dir / "agent_summary.json").exists()


@pytest.mark.parametrize("ran_with_parent_child", [True, False])
def test_write_summary_stops_when_only_one_side_uses_parent_child(ran_with_parent_child, parent_child, structure_path, tmp_path):
    # [chunking] path는 같고 [parent_child]만 켜거나 끈 설정이다. 검색 결과의 chunk_id가 있는 파일이 서로 다르다.
    run_dir = tmp_path / "run"
    settings = load_settings()
    without = dataclasses.replace(settings, parent_child=None)
    ran, now = (settings, without) if ran_with_parent_child else (without, settings)
    write_run(run_dir, digest(structure_path), runs.parent_child_record(ran))

    with pytest.raises(EvalInputError, match="청크 파일과 다릅니다"):
        write_summary(run_dir, now)


def test_format_summary_shows_one_line_per_category(structure_path):
    questions = load_questions(structure_path.parents[3] / "evaluation/v1/v1_questions_50.json")

    lines = format_summary(summarize(RECORDS, questions)).splitlines()

    assert [line.split(" | ")[0] for line in lines[1:]] == ["단순 사실", "문서 1개", "문서에 없음", "전체"]
    assert lines[0].split(" | ")[1:4] == ["문항", "오류", "다시 씀"]
    assert lines[-1].split(" | ")[1:4] == ["4", "1", "1"]


# --- 에이전트 질문셋(문항에 expected_tools가 있음). 문항과 기록은 모두 지어낸 값이다 ---

def agent_question(qid: str, category: str, *, expected_tools, evidence=(), expected_behavior="answer",
                   scenario=None) -> Question:
    return Question.from_dict({
        "qid": qid, "version": "AGENT", "scenario": scenario, "category": category, "as_of_date": "2024-05-10",
        "history": [], "question": "질문", "expected_behavior": expected_behavior, "expected_tools": list(expected_tools),
        "reference_answer": "답", "key_facts": ["결론"], "must_not": [], "min_key_facts": None,
        "required_key_facts": [], "scoring_note": "", "evidence": list(evidence),
    })


def tool(name: str, kind: str, status: str = "ok", **args) -> dict:
    return {"name": name, "kind": kind, "args": args, "status": status}


def verdict(*, refused=False, asked_user=False, matched=(1,), must_not_hit=False) -> dict:
    return {"refused": refused, "asked_user": asked_user, "must_not_hit": must_not_hit,
            "matched_key_facts": list(matched)}


RETRIEVE = "retrieve_with_query_and_doc_ids"
AGENT_QUESTIONS = {q.qid: q for q in [
    agent_question("AG-R-MT-01", "MT", scenario="R", expected_tools=["retrieve", "clients"], evidence=[
        {"doc_id": "A", "page": 1, "quote": "단일 건 5억 원 이상의 실적"},
        {"client_id": "C001", "field": "projects", "quote": "그룹웨어 구축 4.2억원"}]),
    agent_question("AG-T-MT-01", "MT", scenario="T", expected_tools=["clients"], evidence=[
        {"client_id": "C002", "field": "staff", "quote": "윤태호 PM 특급"}]),
    agent_question("AG-SS-01", "SS", expected_tools=["notices"], evidence=[{"doc_id": "A", "page": None, "quote": None}]),
    agent_question("AG-NT-01", "NT", expected_tools=[]),
    agent_question("AG-AC-01", "AC", expected_tools=[], expected_behavior="ask_user"),
    agent_question("AG-AB-01", "AB", expected_tools=["retrieve"], expected_behavior="abstain"),
]}


def agent_records() -> list[dict]:
    # 필수 도구를 모두 부르고 근거도 모두 받았다. 같은 검색을 한 번 더 했고, 필수가 아닌 계산 도구도 불렀다.
    resolve = record("AG-R-MT-01", "MT", searches=[[hit("A#0000")]], citations=[
        citation("A", 1),
        {"number": 2, "doc_id": None, "title": "가람웨어", "page": None, "quote": "실적", "client_id": "C001", "field": "projects"},
        {"number": 3, "doc_id": None, "title": "가람웨어", "page": None, "quote": "인력", "client_id": "C001", "field": "staff"}])
    resolve["tool_calls"] = [tool(RETRIEVE, "retrieve", query="실적", doc_ids=["A"]),
                             tool(RETRIEVE, "retrieve", query="실적", doc_ids=["A"]),
                             tool("select_profile_with_client_ids", "clients", client_ids=["C001"]),
                             tool("calculate", "calculate", expression="5-4.2")]
    resolve["clients"] = [{"client_id": "C001", "fields": ["clients", "projects", "qualifications", "staff"]}]
    # 고객사는 찾았지만 조건 검색이라 인력 행을 받지 못했다.
    team = record("AG-T-MT-01", "MT")
    team["tool_calls"] = [tool("select_clients_with_profile", "clients", qualification_type="직접생산확인")]
    team["clients"] = [{"client_id": "C002", "fields": ["clients", "qualifications"]}]
    # 필수 도구(metadata 조회)를 부르지 않고 본문만 검색했다.
    single = record("AG-SS-01", "SS", searches=[[hit("A#0000")]])
    single["tool_calls"] = [tool(RETRIEVE, "retrieve", query="예산")]
    # 인사에 도구를 불렀다.
    no_tool = record("AG-NT-01", "NT")
    no_tool["tool_calls"] = [tool("select_rfp_with_metadata", "notices", keywords=["그룹웨어"])]
    # 되물어야 하는데 하나를 골라 답했다.
    ambiguous = record("AG-AC-01", "AC")
    # 인자가 틀려 한 번 실패한 뒤 다시 불렀고, 근거가 없다고 답했다.
    absent = record("AG-AB-01", "AB", searches=[[hit("A#0000")]])
    absent["tool_calls"] = [tool(RETRIEVE, "retrieve", status="error", query=None), tool(RETRIEVE, "retrieve", query="낙찰 업체")]
    return [resolve, team, single, no_tool, ambiguous, absent]


AGENT_CONTEXTS = {"AG-R-MT-01": [{"chunk_id": "A#0000", "doc_id": "A", "text": "[A | 기관 | 사업]\n단일 건 5억 원\n이상의  실적을 보유한 자"}]}
AGENT_JUDGMENTS = {
    "AG-R-MT-01": {"success": True, "status": "scored", "verdict": verdict()},
    "AG-T-MT-01": {"success": False, "status": "scored", "verdict": verdict(matched=())},
    "AG-SS-01": {"success": False, "status": "scored", "verdict": verdict(refused=True, matched=())},
    "AG-NT-01": {"success": True, "status": "scored", "verdict": verdict()},
    "AG-AC-01": {"success": False, "status": "scored", "verdict": verdict()},
    "AG-AB-01": {"success": True, "status": "scored", "verdict": verdict(refused=True, matched=())},
}


def agent_summary(**options) -> dict:
    return summarize(agent_records(), AGENT_QUESTIONS, contexts=AGENT_CONTEXTS, **options)


def test_tool_selection_counts_missing_extra_error_and_repeated_calls():
    tools = agent_summary()["overall"]["tool_selection"]

    assert tools["questions"] == 6
    # SS-01만 필수 도구(notices)를 부르지 않았다. 오류로 끝난 호출은 부른 것으로 치지 않지만 AB-01은 다시 불러 성공했다.
    assert tools["required_tools_called"] == {"rate": 0.833, "count": 5, "of": 6}
    assert tools["missing_by_kind"] == {"notices": 1}
    # 근거가 있는 세 문항 모두 그 공고와 고객사는 찾았다. 인력 행을 받았는지는 evidence에서 본다.
    assert tools["targets_found"] == {"rate": 1.0, "count": 3, "of": 3}
    assert tools["extra_calls_by_kind"] == {"calculate": 1, "retrieve": 1, "notices": 1}
    assert (tools["questions_with_error_call"], tools["error_calls_by_name"]) == (1, {RETRIEVE: 1})
    assert tools["duplicate_calls"] == 1
    # 도구를 쓰지 않아야 하는 유형은 NT뿐이다. 필수 도구가 없는 되묻기 문항(AC-01)은 세지 않는다.
    assert tools["no_tool_questions"]["without_tool"] == {"rate": 0.0, "count": 0, "of": 1}
    assert tools["no_tool_questions"]["tool_calls"]["max"] == 1


def test_evidence_is_matched_by_quote_and_client_field_when_there_are_no_search_labels():
    evidence = agent_summary()["overall"]["evidence"]

    # 인용문은 공백이 달라도 찾는다. metadata 근거(SS-01)와 인력 행(T-MT-01)은 받지 못했다.
    assert evidence["by_kind"] == {
        "notice_quote": {"rate": 1.0, "count": 1, "of": 1},
        "client": {"rate": 0.5, "count": 1, "of": 2},
        "notice_metadata": {"rate": 0.0, "count": 0, "of": 1},
    }
    assert evidence["questions"] == 3
    assert evidence["all_found"] == {"rate": 0.333, "count": 1, "of": 3}
    # 받은 자료(contexts)를 주지 않으면 계산하지 않는다.
    assert summarize(agent_records(), AGENT_QUESTIONS)["overall"]["evidence"] is None


def test_client_citations_are_compared_by_client_and_field():
    citations = agent_summary()["overall"]["citations"]

    assert citations["citation_doc_in_evidence"] == {"rate": 1.0, "count": 1, "of": 1}
    # 실적 행은 정답 근거와 같고, 인력 행은 정답 근거에 없다.
    assert citations["citation_client_in_evidence"] == {"rate": 0.5, "count": 1, "of": 2}
    # 되묻는 문항과 도구가 필요 없는 문항은 출처가 없어도 되므로 분모에서 뺀다. 근거 없음 문항은 따로 센다.
    assert citations["answers_with_citation"] == {"rate": 0.333, "count": 1, "of": 3}
    assert citations["no_answer_citations"]["count"] == 1


def test_behavior_table_uses_the_judge_verdict():
    behavior = agent_summary(judgments=AGENT_JUDGMENTS)["overall"]["behavior"]

    assert behavior["expected_vs_actual"] == {
        # SS-01은 답해야 하는데 정보가 없다고 했다(과한 기권).
        "answer": {"answer": 3, "abstain": 1, "ask_user": 0, "none": 0},
        "abstain": {"answer": 0, "abstain": 1, "ask_user": 0, "none": 0},
        # AC-01은 되묻지 않고 답했다(되묻기 누락).
        "ask_user": {"answer": 1, "abstain": 0, "ask_user": 0, "none": 0},
    }
    # answer 문항 4개 중 결론(첫 key_facts)을 말한 것은 R-MT-01, NT-01이다.
    assert behavior["conclusion_correct"] == {"rate": 0.5, "count": 2, "of": 4}
    assert agent_summary()["overall"]["behavior"] is None


def test_failures_of_agent_questions_are_split_into_tool_evidence_and_answer():
    summary = agent_summary(judgments=AGENT_JUDGMENTS)

    # SS-01: 필수 도구를 안 부름. T-MT-01: 불렀지만 인력 행을 못 받음. AC-01: 근거가 필요 없는데 행동이 틀림.
    assert summary["overall"]["failure_causes"] == {
        "failed": 3, "failed_missing_tool": 1, "failed_without_evidence": 1, "failed_with_evidence": 1}


def test_tokens_per_success_and_multi_tool_ratio():
    summary = agent_summary(judgments=AGENT_JUDGMENTS)

    # 문항마다 입력 400 + 출력 50 토큰. 6문항 중 3문항이 성공했다.
    assert summary["overall"]["tokens"] == {
        "agent_input_tokens_per_call": 100, "tokens_per_success": 900, "failed_token_share": 0.5}
    assert agent_summary()["overall"]["tokens"]["tokens_per_success"] is None
    # 여러 도구 문항은 도구를 평균 2.5번, 단순 문항(SS, NT)은 1번 불렀다.
    assert summary["multi_tool_ratio"] == {"tool_calls": 2.5, "llm_calls": 1.0, "tokens": 1.0, "latency_sec": 1.0}
    assert list(summary["by_scenario"]) == ["R", "T"]
    assert summary["by_scenario"]["T"]["tool_selection"]["questions"] == 1
    text = format_summary(summary)
    assert "여러 도구 | 2 |" in text
    assert "도구 선택: 필수 도구를 모두 부른 문항 5/6" in text
    assert "ask_user → answer 1" in text


def test_question_sets_without_expected_tools_have_no_agent_only_metrics(structure_path):
    questions = load_questions(structure_path.parents[3] / "evaluation/v1/v1_questions_50.json")

    summary = summarize(RECORDS, questions)

    assert summary["overall"]["tool_selection"] is None
    assert (summary["by_scenario"], summary["multi_tool_ratio"]) == ({}, None)
    assert "도구 선택" not in format_summary(summary)
