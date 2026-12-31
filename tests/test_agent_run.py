"""평가 실행기(evaluation/agent/agent_run.py). RFP_DATABASE_URL이 있을 때만 실행한다.

LLM만 가짜(tests/fake_llm.py)이고 그래프, 도구, DB는 서버와 같다. 검색은 가상 공고(SampleRetriever)를 쓴다.
"""

import argparse
import asyncio
import hashlib
import json
import shutil

import httpx
import openai
import pytest
from fake_llm import ScriptedChatModel, answer, call
from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool

from evaluation import corpus
from evaluation.agent.agent_run import RunStopped, _build_parser, run
from evaluation.generation.__main__ import main as score_main
from evaluation.generation.files import load_answers, load_questions, load_run_info, run_paths, run_question_path
from evaluation.generation.schema import EvalInputError
from src.agents.nodes import kst_today
from src.config import DEFAULT_CONFIG_FILE, PROJECT_ROOT, ConfigurationError, load_settings
from src.db import crud
from src.db.database import create_engine, create_session_factory
from src.retrieval.parent_reranker import PairScore, ParentPoolRerankingRetriever
from src.retrieval.sample_retriever import SampleRetriever

# 실험 이름은 실험설정 파일 이름과 같아야 한다.
RUN = "01-baseline"

FACT = {
    "qid": "V1-F-01", "category": "simple_fact", "history": [], "question": "스마트 가로등 통합관제 보안 요구사항은?",
    "answerable": "yes", "expected_behavior": "answer", "reference_answer": "개인정보를 암호화해 저장한다.",
    "key_facts": ["개인정보 암호화"], "must_not": [], "min_key_facts": None, "required_key_facts": [],
    "scoring_note": "", "review_note": "",
    "evidence": [{"doc_id": "R923", "file_name": "x.hwp", "quote": "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다.",
                  "page": 31, "section": None}],
    "absence_check": None,
}
ABSENT = {
    **FACT, "qid": "V1-N-01", "category": "not_in_document", "question": "우주 발사체 공고 있어?", "answerable": "no",
    "expected_behavior": "no_answer", "reference_answer": "없습니다.", "key_facts": [], "evidence": [],
    "absence_check": {"scope": "all", "doc_ids": [], "search_terms": ["우주"], "near_miss": "", "near_miss_evidence": []},
}
FOLLOW_UP = {
    **FACT, "qid": "V1-C-01", "category": "follow_up", "question": "그 사업 관리자 인증은?",
    "history": [{"role": "user", "content": "스마트 가로등 통합관제 예산은?"},
                {"role": "assistant", "content": "3억 5천만 원입니다."}],
    "key_facts": ["2단계 인증"], "reference_answer": "2단계 인증을 적용한다.",
    "evidence": [{"doc_id": "R923", "file_name": "x.hwp", "quote": "관리자 계정은 2단계 인증을 적용하여야 한다.",
                  "page": 32, "section": None}],
}


def used(message: AIMessage, input_tokens: int, output_tokens: int) -> AIMessage:
    """토큰 수를 붙인 가짜 응답. 실제 ChatOpenAI는 응답마다 usage_metadata를 준다."""
    message.usage_metadata = {"input_tokens": input_tokens, "output_tokens": output_tokens,
                              "total_tokens": input_tokens + output_tokens}
    return message


@pytest.fixture
def data_dir(tmp_path, monkeypatch, sample_documents):
    """가상 공고 4건을 적재한 테스트 DB와, 문항 3개짜리 질문셋을 둔 데이터 폴더."""
    directory = tmp_path / "data"
    questions = directory / "evaluation/v1/v1_questions_50.json"
    questions.parent.mkdir(parents=True)
    questions.write_text(json.dumps([{**q, "version": "V1"} for q in (FACT, ABSENT, FOLLOW_UP)], ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("RFP_DATA_DIR", str(directory))
    config_file = tmp_path / f"{RUN}.toml"
    config_file.write_bytes((PROJECT_ROOT / DEFAULT_CONFIG_FILE).read_bytes())
    monkeypatch.setenv("RFP_CONFIG_FILE", str(config_file))
    for name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
        monkeypatch.setenv(name, "false")
    return directory


def questions_file(name: str):
    """data_dir fixture가 정한 데이터 폴더 안의 질문셋 파일."""
    return load_settings().data_dir / "evaluation" / name


V1_FILE = "v1/v1_questions_50.json"


def execute(responses: list, *options: str, questions: str | None = V1_FILE,
            model: type[ScriptedChatModel] = ScriptedChatModel, retriever=None) -> tuple[int, ScriptedChatModel]:
    """questions는 data/evaluation/ 안의 질문셋 파일. None이면 --questions를 주지 않는다. retriever를 주지 않으면 SampleRetriever다."""
    llm = model(responses=responses)
    args = _build_parser().parse_args(["--run", RUN, "--yes", *(["--questions", str(questions_file(questions))] if questions else []), *options])
    code = asyncio.run(run(args, llm=llm, retriever=retriever or SampleRetriever()))
    return code, llm


def read_jsonl(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_writes_files_the_judge_reads(data_dir):
    code, llm = execute([
        used(call("retrieve_with_query_and_doc_ids", query="보안 요구사항", doc_ids=["R923"]), 100, 10),
        used(answer("개인정보는 암호화해 저장해야 합니다. [1]",
                    ("R923#0006", "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다.")), 300, 30),
        call("select_rfp_with_metadata", keywords=["우주"]),
        answer("조건에 맞는 공고를 찾지 못했습니다."),
        answer("관리자 계정에는 2단계 인증을 적용합니다."),
    ])

    assert code == 0
    paths = run_paths(data_dir, RUN, "agent")
    questions = load_questions(data_dir / "evaluation/v1/v1_questions_50.json")
    answers, warnings = load_answers(paths.answers, questions)
    assert warnings == []
    info = load_run_info(paths.run_info)
    assert (info.context_mode, info.question_set, info.raw["agent"]["recursion_limit"]) == ("retrieved", "V1", 25)

    fact = answers["V1-F-01"]
    assert fact.answer == "개인정보는 암호화해 저장해야 합니다. [1]"
    assert fact.error is None
    # 검색 도구가 준 chunk는 chunk_id와 함께 contexts에 들어간다.
    assert [(c.chunk_id, c.doc_id) for c in fact.contexts][:1] == [("R923#0006", "R923")]
    # 도구를 부른 호출과 답변을 낸 호출의 토큰을 더한다.
    assert (fact.input_tokens, fact.output_tokens) == (400, 40)

    records = {row["qid"]: row for row in read_jsonl(paths.dir / "agent_records.jsonl")}
    assert [call["node"] for call in records["V1-F-01"]["llm_calls"]] == ["agent", "agent"]
    assert records["V1-F-01"]["citations"][0]["page"] == 31
    # 검색기 단계에서 점수와 순위를 남긴다. LLM에게 가는 도구 결과에는 점수가 없다.
    search = records["V1-F-01"]["searches"][0]
    assert (search["query"], search["doc_ids"], search["top_k"]) == ("보안 요구사항", ["R923"], 4)
    assert all("score" in hit for hit in search["hits"])

    # 문서에 없는 질문: metadata 도구가 아무것도 찾지 못하면 contexts도 비어 있다.
    assert answers["V1-N-01"].contexts == ()
    assert records["V1-N-01"]["tool_calls"] == [
        {"name": "select_rfp_with_metadata", "kind": "notices", "args": {"keywords": ["우주"]}, "status": "ok"}]

    summary = json.loads((paths.dir / "agent_summary.json").read_text(encoding="utf-8"))
    assert summary["overall"]["questions"] == 3
    assert summary["overall"]["tool_calls"]["total"] == 2
    assert summary["by_category"]["simple_fact"]["citations"]["citation_page_in_evidence"]["rate"] == 1.0


def use_parent_child(data_dir):
    """parent 청크 파일을 두고 설정에 [parent_child]를 넣는다. parent 파일을 돌려준다."""
    parent = data_dir / "processed/chunks/parent-v1/structure_chunks.jsonl"
    parent.parent.mkdir(parents=True)
    # 실행이 끝나면 요약(agent_summary.json)이 이 파일을 청크 파일로 읽는다.
    parent.write_text(json.dumps(dict(chunk_id="R923#0006", doc_id="R923", text="[머리말]\n본문", pages=[31],
                                      spans=[["", 31, 0, 2]])), encoding="utf-8")
    with load_settings().config_file.open("a", encoding="utf-8") as stream:
        stream.write('\n[parent_child]\nparent_path = "processed/chunks/parent-v1/structure_chunks.jsonl"\ncandidate_k = 20\n')
    return parent


def test_parent_child_setting_is_recorded(data_dir):
    # 검색 결과의 chunk_id는 parent 파일의 것이므로, 어느 파일이었는지 남아야 결과를 다시 볼 수 있다.
    execute([answer("안녕하세요.")], "--qid", "V1-F-01")
    paths = run_paths(data_dir, RUN, "agent")
    assert load_run_info(paths.run_info).raw["retrieval"]["parent_child"] is None

    shutil.rmtree(paths.dir.parent)
    parent = use_parent_child(data_dir)
    execute([answer("안녕하세요.")], "--qid", "V1-F-01")

    assert load_run_info(paths.run_info).raw["retrieval"]["parent_child"] == {
        "parent_path": "processed/chunks/parent-v1/structure_chunks.jsonl",
        "parent_sha256": hashlib.sha256(parent.read_bytes()).hexdigest(),
        "candidate_k": 20,
    }


def test_history_is_given_before_the_question(data_dir):
    _, llm = execute([answer("관리자 계정에는 2단계 인증을 적용합니다.")], "--qid", "V1-C-01")

    contents = [message.content for message in llm.calls[0]]
    assert contents[1:] == ["스마트 가로등 통합관제 예산은?", "3억 5천만 원입니다.", "그 사업 관리자 인증은?"]


def test_recursion_limit_ends_the_question_and_keeps_what_was_found(data_dir):
    looping = [call("retrieve_with_query_and_doc_ids", query=f"보안 {n}", doc_ids=["R923"]) for n in range(5)]

    code, _ = execute(looping, "--qid", "V1-F-01", "--recursion-limit", "4")

    assert code == 0
    paths = run_paths(data_dir, RUN, "agent")
    [row] = read_jsonl(paths.answers)
    assert row["answer"] is None
    assert row["error"] == "반복 한도(4 step)를 넘었습니다."
    assert {context["doc_id"] for context in row["contexts"]} == {"R923"}
    [record] = read_jsonl(paths.dir / "agent_records.jsonl")
    assert record["error_kind"] == "recursion_limit"
    assert len(record["tool_calls"]) == 2


def test_answers_wrong_twice_are_recorded_as_answer_format_error_with_both_drafts(data_dir):
    execute([
        answer("번호가 틀린 첫 답변 [2]", ("R923#0006", None)),
        answer("번호가 틀린 둘째 답변 [3]", ("R923#0006", None)),
    ], "--qid", "V1-F-01")

    paths = run_paths(data_dir, RUN, "agent")
    [record] = read_jsonl(paths.dir / "agent_records.jsonl")
    assert record["error_kind"] == "answer_format"
    # 첫 답변은 agent가 내고, 다시 쓴 답변만 answer node의 호출이다.
    assert [call["node"] for call in record["llm_calls"]] == ["agent", "answer"]
    # 저장하지 못한 답변(AnswerDraft 호출)은 대화에 남지만 도구 호출로 세지 않는다.
    assert record["tool_calls"] == []
    assert [(d["content"], d["kind"]) for d in record["rejected_drafts"]] == [
        ("번호가 틀린 첫 답변 [2]", "marker_mismatch"), ("번호가 틀린 둘째 답변 [3]", "marker_mismatch")]
    # 오류 문구에는 버린 답변 본문 대신 횟수와 마지막 이유만 남는다.
    assert record["error"].startswith("AnswerFormatError: 출처가 틀린 답변 2번. 마지막 이유: 답변 본문의 번호")
    assert "둘째 답변" not in record["error"]
    [row] = read_jsonl(paths.answers)
    assert (row["answer"], row["error"]) == (None, record["error"])
    rewrites = json.loads((paths.dir / "agent_summary.json").read_text(encoding="utf-8"))["overall"]["answer_rewrites"]
    assert (rewrites["recovered"], rewrites["failed"], rewrites["rejected_by_kind"]) == (0, 1, {"marker_mismatch": 2})


def test_answer_given_together_with_a_search_is_not_counted_as_a_tool_call(data_dir):
    together = call("retrieve_with_query_and_doc_ids", query="보안 요구사항", doc_ids=["R923"])
    together.tool_calls.extend(answer("아직 모릅니다.").tool_calls)
    execute([together, answer("개인정보는 암호화해 저장해야 합니다.")], "--qid", "V1-F-01")

    paths = run_paths(data_dir, RUN, "agent")
    [record] = read_jsonl(paths.dir / "agent_records.jsonl")
    # 함께 낸 답변은 받지 않고, 검색 결과를 본 뒤 다시 낸 답변을 저장한다.
    assert [(tool["name"], tool["status"]) for tool in record["tool_calls"]] == [("retrieve_with_query_and_doc_ids", "ok")]
    assert (record["error_kind"], record["rejected_drafts"]) == (None, [])
    [row] = read_jsonl(paths.answers)
    assert row["answer"] == "개인정보는 암호화해 저장해야 합니다."


def test_answer_rewritten_once_is_saved_and_the_rejected_draft_is_recorded(data_dir):
    execute([
        # 도구를 부르지 않았으므로 어떤 source_id도 도구 결과에 없다.
        answer("예산은 3억 원입니다. [1]", ("R999#0001", None)),
        answer("공고 문서에서 근거를 찾지 못했습니다."),
    ], "--qid", "V1-F-01")

    paths = run_paths(data_dir, RUN, "agent")
    [record] = read_jsonl(paths.dir / "agent_records.jsonl")
    assert (record["error_kind"], record["result_type"]) == (None, "answer")
    assert [(d["source_ids"], d["kind"]) for d in record["rejected_drafts"]] == [(["R999#0001"], "unknown_source")]
    [row] = read_jsonl(paths.answers)
    assert row["answer"] == "공고 문서에서 근거를 찾지 못했습니다."
    rewrites = json.loads((paths.dir / "agent_summary.json").read_text(encoding="utf-8"))["overall"]["answer_rewrites"]
    assert (rewrites["questions_rewritten"]["count"], rewrites["recovered"], rewrites["failed"]) == (1, 1, 0)


def test_resume_runs_only_the_remaining_questions(data_dir):
    execute([answer("첫 답변")], "--qid", "V1-F-01")
    paths = run_paths(data_dir, RUN, "agent")

    with pytest.raises(Exception, match="이미 있습니다"):
        execute([], "--qid", "V1-F-01", "--qid", "V1-N-01")
    _, llm = execute([answer("두 번째 답변")], "--qid", "V1-F-01", "--qid", "V1-N-01", "--resume")

    assert [row["qid"] for row in read_jsonl(paths.answers)] == ["V1-F-01", "V1-N-01"]
    assert len(llm.calls) == 1


def test_resume_drops_an_answer_written_without_its_record(data_dir, capsys):
    execute([answer("첫 답변")], "--qid", "V1-F-01")
    paths = run_paths(data_dir, RUN, "agent")
    # 답변을 쓰고 기록을 쓰기 전에 멈춘 문항: answers.jsonl에만 줄이 있다.
    [first] = read_jsonl(paths.answers)
    with paths.answers.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({**first, "qid": "V1-N-01", "answer": "멈추기 전의 답변"}, ensure_ascii=False) + "\n")

    execute([answer("다시 푼 답변")], "--qid", "V1-F-01", "--qid", "V1-N-01", "--resume")

    assert "답변 1줄을 지웠습니다" in capsys.readouterr().out
    assert [row["qid"] for row in read_jsonl(paths.answers)] == ["V1-F-01", "V1-N-01"]
    assert [row["qid"] for row in read_jsonl(paths.dir / "agent_records.jsonl")] == ["V1-F-01", "V1-N-01"]
    # 같은 qid가 두 줄이면 채점이 여기서 멈춘다.
    answers, _ = load_answers(paths.answers, load_questions(questions_file(V1_FILE)))
    assert answers["V1-N-01"].answer != "멈추기 전의 답변"


def test_resume_and_summarize_ignore_a_last_line_cut_while_writing(data_dir, capsys):
    execute([answer("첫 답변")], "--qid", "V1-F-01")
    paths = run_paths(data_dir, RUN, "agent")
    records = paths.dir / "agent_records.jsonl"
    # 쓰다가 멈춘 줄: 줄바꿈이 없고 한글 글자의 중간에서 끊겼다.
    cut = '{"qid": "V1-N-01", "answer": "없습니'.encode()[:-1]
    for path in (paths.answers, records):
        with path.open("ab") as stream:
            stream.write(cut)

    assert execute([], "--summarize", questions=None)[0] == 0
    assert "agent_records.jsonl의 마지막 줄(2번째)이 깨져 있어 무시했습니다" in capsys.readouterr().err
    assert json.loads((paths.dir / "agent_summary.json").read_text(encoding="utf-8"))["overall"]["questions"] == 1

    execute([answer("두 번째 답변")], "--qid", "V1-F-01", "--qid", "V1-N-01", "--resume")

    assert [row["qid"] for row in read_jsonl(paths.answers)] == ["V1-F-01", "V1-N-01"]
    assert [row["qid"] for row in read_jsonl(records)] == ["V1-F-01", "V1-N-01"]


class BindingChatModel(ScriptedChatModel):
    """실제 모델처럼 bind_tools가 도구 설명을 호출 인자(tools)에 넣는 가짜 LLM."""

    def bind_tools(self, tools, **kwargs):
        return self.bind(tools=[convert_to_openai_tool(tool) for tool in tools])


def test_prompts_and_tool_descriptions_given_to_the_llm_are_recorded_per_node(data_dir):
    # answer node는 출처가 틀린 답변을 다시 쓰게 할 때만 LLM을 부른다. 그 입력도 남도록 틀린 답변을 먼저 낸다.
    execute([answer("첫 답변 [1]", ("R999#0001", None)), answer("첫 답변")], "--qid", "V1-F-01", model=BindingChatModel)
    paths = run_paths(data_dir, RUN, "agent")

    inputs = load_run_info(paths.run_info).raw["agent"]["llm_inputs"]
    assert set(inputs) == {"agent", "answer"}
    # 지시문은 오늘 날짜를 채운, 모델이 받은 그대로다.
    assert "오늘 날짜" in inputs["agent"]["system_prompt"] and "{today}" not in inputs["agent"]["system_prompt"]
    assert inputs["answer"]["system_prompt"] != inputs["agent"]["system_prompt"]
    tools = {tool["function"]["name"]: tool["function"] for tool in inputs["agent"]["tools"]}
    # agent는 정보를 찾는 도구 7개와 답변을 내는 AnswerDraft를 받는다. AnswerDraft만 strict다.
    assert set(tools) == {"select_rfp_with_metadata", "select_metadata_with_doc_ids", "retrieve_with_query_and_doc_ids",
                          "select_clients_with_profile", "select_profile_with_client_ids", "calculate", "days_between",
                          "AnswerDraft"}
    assert [name for name, tool in tools.items() if tool.get("strict")] == ["AnswerDraft"]
    assert tools["retrieve_with_query_and_doc_ids"]["description"].startswith("공고 본문에서")
    assert "query" in tools["retrieve_with_query_and_doc_ids"]["parameters"]["properties"]
    # answer node는 다시 쓰게 할 때 도구 없이 답변 형식(AnswerDraft)만 받는다.
    assert [tool["function"]["name"] for tool in inputs["answer"]["tools"]] == ["AnswerDraft"]

    # 이어서 실행해도 처음 실행한 때의 값을 지킨다.
    info = json.loads(paths.run_info.read_text(encoding="utf-8"))
    info["agent"]["llm_inputs"]["agent"]["system_prompt"] = "처음 값"
    paths.run_info.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    execute([answer("두 번째 답변")], "--qid", "V1-N-01", "--resume", model=BindingChatModel)
    assert load_run_info(paths.run_info).raw["agent"]["llm_inputs"]["agent"]["system_prompt"] == "처음 값"


def test_node_inputs_are_recorded_even_when_the_run_stops(data_dir):
    response = httpx.Response(401, request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"))
    error = openai.AuthenticationError("Incorrect API key provided: sk-proj-secret", response=response, body=None)

    with pytest.raises(RunStopped):
        execute([error], "--qid", "V1-F-01")

    inputs = load_run_info(run_paths(data_dir, RUN, "agent").run_info).raw["agent"]["llm_inputs"]
    # 가짜 LLM의 bind_tools는 도구를 넘기지 않으므로 tools는 null이다. answer는 부르기 전에 멈췄다.
    assert set(inputs) == {"agent"} and inputs["agent"]["tools"] is None
    assert "sk-proj-secret" not in json.dumps(inputs)


def test_authentication_failure_stops_the_run_without_recording(data_dir):
    response = httpx.Response(401, request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"))
    error = openai.AuthenticationError("Incorrect API key provided: sk-proj-secret", response=response, body=None)

    with pytest.raises(RunStopped) as stopped:
        execute([error], "--qid", "V1-F-01")

    assert "sk-proj-secret" not in str(stopped.value)
    assert not run_paths(data_dir, RUN, "agent").answers.exists()


def _api_errors() -> list:
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    return [
        openai.RateLimitError("Rate limit reached", response=httpx.Response(429, request=request),
                              body={"code": "rate_limit_exceeded"}),
        openai.APITimeoutError(request=request),
        openai.APIConnectionError(request=request),
        openai.InternalServerError("Server error", response=httpx.Response(500, request=request), body=None),
    ]


@pytest.mark.parametrize("error", _api_errors(), ids=lambda error: type(error).__name__)
def test_temporary_api_error_stops_the_run_and_resume_answers_that_question(data_dir, error):
    # 분당 한도, 타임아웃, 연결 오류, 서버 오류는 다시 하면 되는 실패라 문항의 결과로 남기지 않는다.
    with pytest.raises(RunStopped, match="--resume"):
        execute([answer("첫 답변"), error], "--qid", "V1-F-01", "--qid", "V1-N-01")
    paths = run_paths(data_dir, RUN, "agent")
    assert [row["qid"] for row in read_jsonl(paths.answers)] == ["V1-F-01"]
    assert [row["qid"] for row in read_jsonl(paths.dir / "agent_records.jsonl")] == ["V1-F-01"]

    execute([answer("두 번째 답변")], "--qid", "V1-F-01", "--qid", "V1-N-01", "--resume")

    rows = read_jsonl(paths.answers)
    assert [(row["qid"], row["error"]) for row in rows] == [("V1-F-01", None), ("V1-N-01", None)]


def test_other_error_is_recorded_as_the_result_of_that_question(data_dir):
    # 잘못된 요청(입력이 너무 긴 경우 등)은 다시 해도 같으므로 그 문항의 실패로 남기고 다음 문항으로 간다.
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    error = openai.BadRequestError("context_length_exceeded sk-proj-secret",
                                   response=httpx.Response(400, request=request), body=None)

    execute([error, answer("두 번째 답변")], "--qid", "V1-F-01", "--qid", "V1-N-01")

    records = read_jsonl(run_paths(data_dir, RUN, "agent").dir / "agent_records.jsonl")
    assert [(row["qid"], row["error_kind"], row["error"]) for row in records] == [
        ("V1-F-01", "other", "BadRequestError"), ("V1-N-01", None, None)]


def test_tracing_must_be_off(data_dir, monkeypatch):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")

    with pytest.raises(ConfigurationError, match="LANGSMITH_TRACING"):
        execute([], "--qid", "V1-F-01")


def test_run_name_must_follow_the_naming_rule(data_dir):
    with pytest.raises(EvalInputError, match="실험 이름"):
        execute([], "--run", "../Other")


def test_run_name_must_match_the_setting_file(data_dir):
    with pytest.raises(EvalInputError, match="RFP_CONFIG_FILE=configs/02-top-k-9.toml"):
        execute([], "--run", "02-top-k-9")
    assert not (data_dir / "runs").exists()


def test_setting_copy_is_kept_and_a_changed_setting_stops_resume(data_dir, tmp_path):
    execute([answer("첫 답변")], "--qid", "V1-F-01")
    config_file, copy = tmp_path / f"{RUN}.toml", data_dir / "runs" / RUN / "setting.toml"
    assert copy.read_bytes() == config_file.read_bytes()

    config_file.write_text(config_file.read_text(encoding="utf-8").replace("top_k = 4", "top_k = 9"), encoding="utf-8")
    with pytest.raises(EvalInputError, match="새 번호"):
        execute([], "--qid", "V1-N-01", "--resume")
    assert len(read_jsonl(run_paths(data_dir, RUN, "agent").answers)) == 1


def test_generation_result_of_the_same_experiment_is_left_alone(data_dir):
    generation = run_paths(data_dir, RUN)
    generation.dir.mkdir(parents=True)
    generation.answers.write_text("생성 베이스라인", encoding="utf-8")

    code, _ = execute([answer("에이전트 답변")], "--qid", "V1-F-01")

    assert code == 0
    assert generation.answers.read_text(encoding="utf-8") == "생성 베이스라인"


def test_metadata_given_to_the_llm_is_recorded_once_per_document(data_dir):
    execute([call("select_rfp_with_metadata", project_name="스마트 가로등 통합관제"),
             call("select_metadata_with_doc_ids", doc_ids=["R923"]), answer("답변")], "--qid", "V1-F-01")

    [record] = read_jsonl(run_paths(data_dir, RUN, "agent").dir / "agent_records.jsonl")
    assert [value for value in record["metadata"] if value["doc_id"] == "R923"] == [
        {"doc_id": "R923", "budget_krw": 350000000, "duration_text": "계약일로부터 8개월"}]


def test_searches_called_together_share_a_turn(data_dir):
    together = call("retrieve_with_query_and_doc_ids", query="보안", doc_ids=["R923"])
    together.tool_calls.append({**together.tool_calls[0], "id": "second", "args": {"query": "인증", "doc_ids": ["R923"]}})
    execute([together, call("retrieve_with_query_and_doc_ids", query="암호화", doc_ids=["R923"]), 
             answer("답변")], "--qid", "V1-F-01")

    [record] = read_jsonl(run_paths(data_dir, RUN, "agent").dir / "agent_records.jsonl")
    turns = {search["query"]: search["turn"] for search in record["searches"]}
    assert turns == {"보안": 1, "인증": 1, "암호화": 2}


class LengthScorer:
    """본문이 길수록 점수가 높은 가짜 CE. 모델을 올리지 않는다."""

    async def score(self, query, texts):
        return [PairScore(float(len(text)), 8, 8) for text in texts]


def test_parents_scored_by_the_cross_encoder_are_recorded_without_their_text(data_dir):
    """CE 검색기면 LLM이 받은 parent(hits)뿐 아니라 CE가 점수를 매긴 parent 전체를 searches의 rerank에 남긴다."""
    reranker = ParentPoolRerankingRetriever(SampleRetriever(), LengthScorer(), pool_k=6)
    # 가상 공고에서 이 질의에 걸리는 chunk는 8개다. 그중 pool_k(6)개가 CE로 가고 top_k(4)개가 LLM으로 간다
    execute([call("retrieve_with_query_and_doc_ids", query="보안 시스템 구축 요구사항"), answer("답변")],
            "--qid", "V1-F-01", retriever=reranker)

    [record] = read_jsonl(run_paths(data_dir, RUN, "agent").dir / "agent_records.jsonl")
    [search] = record["searches"]
    candidates = search["rerank"]["candidates"]
    assert search["rerank"]["child_count"] is None
    assert (len(search["hits"]), len(candidates)) == (4, 6)
    # CE 순위 순서이고, 앞의 top_k개가 LLM이 받은 hits다
    assert [c["ce_rank"] for c in candidates] == list(range(1, len(candidates) + 1))
    assert [(c["chunk_id"], c["ce_score"]) for c in candidates[:4]] == [(h["chunk_id"], h["score"]) for h in search["hits"]]
    # CE 전의 순위는 검색기가 돌려준 순서다
    assert sorted(c["rank_before"] for c in candidates) == list(range(1, len(candidates) + 1))
    assert set(candidates[0]) == {"chunk_id", "doc_id", "rank_before", "score_before", "ce_rank", "ce_score", "truncated"}


def test_a_search_without_a_cross_encoder_has_no_rerank_record(data_dir):
    execute([call("retrieve_with_query_and_doc_ids", query="보안 요구사항", doc_ids=["R923"]), answer("답변")],
            "--qid", "V1-F-01")

    [record] = read_jsonl(run_paths(data_dir, RUN, "agent").dir / "agent_records.jsonl")
    assert "rerank" not in record["searches"][0]


@pytest.fixture
def v0_questions(data_dir, monkeypatch):
    """V0 질문 하나. V0 문서 범위는 가상 공고 두 건(R923, R931)으로 바꾼다. R947, R952는 범위 밖이다."""
    monkeypatch.setattr(corpus, "V0_DOC_IDS", ("R923", "R931"))
    path = data_dir / "evaluation/v0/v0_questions_50.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps([{**FACT, "qid": "V0-F-01", "version": "V0"}], ensure_ascii=False), encoding="utf-8")


def test_v0_sees_only_its_documents_in_search_and_metadata(data_dir, v0_questions):
    code, _ = execute([
        call("select_rfp_with_metadata", sort="budget_desc"),
        call("select_metadata_with_doc_ids", doc_ids=["R923", "R947"]),
        call("retrieve_with_query_and_doc_ids", query="학사정보시스템", doc_ids=["R947"]),
        call("retrieve_with_query_and_doc_ids", query="보안 시스템 구축 요구사항"),
        answer("답변"),
    ], questions="v0/v0_questions_50.json")

    assert code == 0
    paths = run_paths(data_dir, RUN, "agent")
    info = load_run_info(paths.run_info)
    assert (info.question_set, info.raw["search_doc_ids"]) == ("V0", ["R923", "R931"])
    [record] = read_jsonl(paths.dir / "agent_records.jsonl")
    assert {value["doc_id"] for value in record["metadata"]} == {"R923", "R931"}
    outside, everywhere = record["searches"]
    assert outside["hits"] == []
    assert {hit["doc_id"] for hit in everywhere["hits"]} <= {"R923", "R931"} and everywhere["hits"]
    assert json.loads((paths.dir / "agent_summary.json").read_text(encoding="utf-8"))["question_set"] == "V0"


def test_document_counts_are_limited_to_the_question_set(data_dir, v0_questions):
    """건수(total)만 세는 조회도 범위를 따라야 LLM이 범위 밖 공고가 있다고 답하지 않는다."""
    async def totals() -> list[int]:
        engine = create_engine(load_settings().database_url)
        try:
            factory = create_session_factory(engine)
            counts = []
            for question_set in ("V0", "V1"):
                async with corpus.scoped_session_factory(factory, question_set)() as session:
                    counts.append((await crud.search_documents(session, min_name_similarity=0.6)).total)
            return counts
        finally:
            await engine.dispose()

    assert asyncio.run(totals()) == [2, 4]


def write_questions(data_dir, name: str, items: list[dict]) -> None:
    path = data_dir / "evaluation" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")


CUSTOM_FILE = "agent/agent_questions.json"
CUSTOM = {**FACT, "qid": "AGENT-01", "version": "AGENT", "category": "tool_choice"}


def test_own_question_file_is_answered_scored_and_summarized(data_dir):
    write_questions(data_dir, CUSTOM_FILE, [CUSTOM])

    code, _ = execute([call("select_rfp_with_metadata", sort="budget_desc"), answer("답변")],
                      questions=CUSTOM_FILE)

    assert code == 0
    paths = run_paths(data_dir, RUN, "agent")
    info = load_run_info(paths.run_info)
    # 데이터 폴더 기준 상대경로로 남겨야 다른 컴퓨터에서도 채점할 수 있다. 문서는 전체에서 찾는다.
    assert info.raw["question_data"]["path"] == f"evaluation/{CUSTOM_FILE}"
    assert (info.question_set, info.raw["search_doc_ids"]) == ("AGENT", None)
    [record] = read_jsonl(paths.dir / "agent_records.jsonl")
    # 예산이 비어 있는 R947은 예산순 조회에서 빠진다.
    assert {value["doc_id"] for value in record["metadata"]} == {"R923", "R931", "R952"}
    # 정해 둔 유형이 아니어도 유형별 요약에 나온다.
    summary = json.loads((paths.dir / "agent_summary.json").read_text(encoding="utf-8"))
    assert list(summary["by_category"]) == ["tool_choice"]
    # 채점기도 같은 파일을 읽는다(채점 모델은 부르지 않는다).
    assert score_main(["estimate", "--run", RUN, "--target", "agent"]) == 0


def test_summary_uses_only_the_judgments_the_scorer_would_use(data_dir):
    execute([answer("첫 답변")], "--qid", "V1-F-01")
    paths = run_paths(data_dir, RUN, "agent")
    # 사람이 실패로 고친 판정. 채점 모델을 부르지 않고 judgments.jsonl에 적힌다.
    override = {"qid": "V1-F-01", "refused": False, "must_not_hit": False, "matched_key_facts": [],
                "faithful": True, "context_kept": None}
    paths.overrides.write_text(json.dumps(override) + "\n", encoding="utf-8")
    assert score_main(["score", "--run", RUN, "--target", "agent", "--no-call", "--limit", "1"], environ={}) == 0

    def summarized() -> dict:
        assert execute([], "--summarize", questions=None)[0] == 0
        return json.loads((paths.dir / "agent_summary.json").read_text(encoding="utf-8"))

    summary = summarized()
    assert summary["overall"]["failure_causes"]["failed"] == 1
    assert summary["overall"]["behavior"]["expected_vs_actual"]["answer"]["answer"] == 1

    # 채점한 뒤 채점 기준을 고치면 그 판정은 옛 기준의 점수다. summary.json처럼 agent_summary.json에서도 뺀다.
    path = questions_file(V1_FILE)
    rows = json.loads(path.read_text(encoding="utf-8"))
    rows[0]["key_facts"] = ["개인정보 암호화", "안전한 알고리즘"]
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    summary = summarized()
    assert summary["overall"]["failure_causes"] is None and summary["overall"]["behavior"] is None
    assert "맞는 채점 결과" in summary["notes"]["failure_causes"]

    # 새 기준으로 다시 적으면(사람 값은 채점 모델 없이 적힌다) 다시 쓴다.
    assert score_main(["score", "--run", RUN, "--target", "agent", "--no-call", "--limit", "1"], environ={}) == 0
    assert summarized()["overall"]["failure_causes"]["failed"] == 1

    # overrides.jsonl에서 줄을 지우면 그 사람 판정은 쓰지 않는다.
    paths.overrides.write_text("", encoding="utf-8")
    assert summarized()["overall"]["failure_causes"] is None


# 에이전트 질문셋(data/evaluation/agent/README.md)의 문항. 근거는 공고와 고객사 프로필이고, 질문한 날과 필수 도구 종류가 있다.
AGENT_FILE = "agent/v0/agent_questions.json"
ELIGIBILITY = {
    "qid": "AGENT-R-MT-01", "version": "AGENT", "scenario": "R", "category": "MT", "as_of_date": "2024-05-10",
    "history": [], "question": "가람웨어가 스마트 가로등 통합관제 사업에 들어갈 수 있어?",
    "expected_behavior": "answer", "expected_tools": ["retrieve", "clients"],
    "reference_answer": "들어갈 수 있습니다.", "key_facts": ["참여할 수 있음"], "must_not": [],
    "min_key_facts": None, "required_key_facts": [], "scoring_note": "",
    "evidence": [
        {"doc_id": "R923", "page": 31, "quote": "개인정보는 안전한 알고리즘으로 암호화하여 저장하여야 한다."},
        {"client_id": "C001", "field": "projects", "quote": "그룹웨어 구축 4.2억원(2023-06 완료)"},
    ],
}


def test_agent_question_runs_on_its_as_of_date_and_records_client_profiles(data_dir, sample_clients):
    write_questions(data_dir, AGENT_FILE, [ELIGIBILITY])

    code, llm = execute([
        call("select_profile_with_client_ids", client_ids=["C001"]),
        # 기준일을 비우면 고객사 도구도 질문한 날을 쓴다.
        call("select_clients_with_profile", qualification_type="직접생산확인"),
        answer("참여할 수 있습니다."),
    ], questions=AGENT_FILE)

    assert code == 0
    # 지시문에 실제 오늘이 아니라 문항의 as_of_date가 들어간다.
    assert all("오늘 날짜: 2024-05-10 금요일" in messages[0].content for messages in llm.calls)
    paths = run_paths(data_dir, RUN, "agent")
    [record] = read_jsonl(paths.dir / "agent_records.jsonl")
    assert record["today"] == "2024-05-10"
    assert [(tool["name"], tool["kind"]) for tool in record["tool_calls"]] == [
        ("select_profile_with_client_ids", "clients"), ("select_clients_with_profile", "clients")]
    # 상세 조회로 받은 C001은 네 종류가 모두, 자격으로만 찾은 다른 고객사는 회사 기본값과 자격만 있다.
    received = {row["client_id"]: row["fields"] for row in record["clients"]}
    assert received["C001"] == ["clients", "projects", "qualifications", "staff"]
    assert all(set(fields) <= {"clients", "qualifications"} for client_id, fields in received.items() if client_id != "C001")
    # 고객사 도구의 결과는 metadata로 읽지 않는다.
    assert record["metadata"] == []

    # 채점 모델이 볼 자료에 고객사 도구의 인자와 결과가 호출마다 들어간다.
    questions = load_questions(data_dir / "evaluation" / AGENT_FILE)
    answers, _ = load_answers(paths.answers, questions)
    contexts = answers["AGENT-R-MT-01"].contexts
    assert [(c.chunk_id, c.doc_id) for c in contexts] == [(None, "고객사"), (None, "고객사")]
    assert contexts[0].text.startswith('select_profile_with_client_ids({"client_ids": ["C001"]}) = ') and "가람웨어" in contexts[0].text
    assert '"as_of_date": "2024-05-10"' in contexts[1].text
    assert score_main(["estimate", "--run", RUN, "--target", "agent"]) == 0

    # 필수 도구 중 본문 검색을 부르지 않았고, 근거 둘 중 고객사 실적만 받았다.
    summary = json.loads((paths.dir / "agent_summary.json").read_text(encoding="utf-8"))
    tools = summary["overall"]["tool_selection"]
    assert tools["required_tools_called"] == {"rate": 0.0, "count": 0, "of": 1}
    assert tools["missing_by_kind"] == {"retrieve": 1}
    assert summary["overall"]["evidence"]["by_kind"] == {
        "notice_quote": {"rate": 0.0, "count": 0, "of": 1}, "client": {"rate": 1.0, "count": 1, "of": 1}}
    assert list(summary["by_scenario"]) == ["R"]


def test_question_without_as_of_date_uses_the_real_today(data_dir):
    _, llm = execute([answer("답변")], "--qid", "V1-F-01")

    assert f"오늘 날짜: {kst_today().isoformat()}" in llm.calls[0][0].content
    [record] = read_jsonl(run_paths(data_dir, RUN, "agent").dir / "agent_records.jsonl")
    assert record["today"] == kst_today().isoformat()


def test_missing_client_profiles_stop_before_calling_the_llm(data_dir):
    # 고객사 프로필을 적재하지 않았다.
    write_questions(data_dir, AGENT_FILE, [ELIGIBILITY])

    with pytest.raises(ConfigurationError, match="고객사 1곳이 clients 테이블에 없습니다: C001.*load-clients"):
        execute([], questions=AGENT_FILE)
    assert not (data_dir / "runs").exists()


def test_unknown_expected_tool_kind_stops_before_calling_the_llm(data_dir):
    # 도구 이름이 아니라 종류로 적어야 한다. 틀린 값이면 필수 도구 호출률이 조용히 0이 된다.
    write_questions(data_dir, AGENT_FILE, [{**ELIGIBILITY, "expected_tools": ["select_clients_with_profile"]}])

    with pytest.raises(EvalInputError, match="AGENT-R-MT-01: expected_tools에 없는 도구 종류입니다: select_clients_with_profile"):
        execute([], questions=AGENT_FILE)
    assert not (data_dir / "runs").exists()


def test_question_file_outside_the_data_dir_is_recorded_as_an_absolute_path(data_dir, tmp_path):
    outside = tmp_path / "elsewhere.json"
    outside.write_text(json.dumps([CUSTOM], ensure_ascii=False), encoding="utf-8")

    assert execute([answer("답변")], questions=str(outside))[0] == 0

    info = load_run_info(run_paths(data_dir, RUN, "agent").run_info)
    assert run_question_path(data_dir, info) == outside.resolve()


@pytest.mark.parametrize(("questions", "message"), [
    ("agent/없는_파일.json", "질문셋 파일이 없습니다: .*없는_파일.json"),
    ("agent", "질문셋 파일이 없습니다"),
    (None, "--questions로 주세요"),
])
def test_missing_question_file_stops_before_anything_is_written(data_dir, questions, message):
    with pytest.raises(EvalInputError, match=message):
        execute([], questions=questions)
    assert not (data_dir / "runs").exists()


@pytest.mark.parametrize(("change", "message"), [
    ({"version": None}, "같은 version"),
    ({"history": [{"role": "system", "content": "x"}]}, "history의 role"),
])
def test_wrong_question_file_stops_before_calling_the_llm(data_dir, change, message):
    write_questions(data_dir, CUSTOM_FILE, [{**CUSTOM, **change}])

    with pytest.raises(EvalInputError, match=message):
        execute([], questions=CUSTOM_FILE)
    assert not (data_dir / "runs").exists()


def test_resume_without_questions_uses_the_first_file(data_dir):
    execute([answer("첫 답변")], "--qid", "V1-F-01")

    execute([answer("둘째 답변")], "--qid", "V1-N-01", "--resume", questions=None)

    assert [row["qid"] for row in read_jsonl(run_paths(data_dir, RUN, "agent").answers)] == ["V1-F-01", "V1-N-01"]


def test_resume_with_another_or_changed_question_file_stops(data_dir):
    execute([answer("첫 답변")], "--qid", "V1-F-01")
    write_questions(data_dir, CUSTOM_FILE, [CUSTOM])

    with pytest.raises(EvalInputError, match="다른 파일이거나"):
        execute([], "--resume", questions=CUSTOM_FILE)
    write_questions(data_dir, V1_FILE, [{**FACT, "version": "V1", "question": "바꾼 질문"}])
    with pytest.raises(EvalInputError, match="내용이 바뀌었습니다"):
        execute([], "--resume")
    assert len(read_jsonl(run_paths(data_dir, RUN, "agent").answers)) == 1


def test_resume_with_a_changed_parent_file_stops_before_calling_the_llm(data_dir):
    # 경로는 같고 내용만 바뀐 파일. 이어서 실행하면 한 폴더에 서로 다른 parent로 답한 문항이 섞인다.
    parent = use_parent_child(data_dir)
    execute([answer("첫 답변")], "--qid", "V1-F-01")
    first = parent.read_text(encoding="utf-8")
    parent.write_text(json.dumps({**json.loads(first), "text": "[머리말]\n바뀐 본문"}), encoding="utf-8")

    with pytest.raises(EvalInputError, match="처음 실행할 때의 parent 청크 파일"):
        execute([answer("둘째 답변")], "--qid", "V1-N-01", "--resume")
    answers = run_paths(data_dir, RUN, "agent").answers
    assert len(read_jsonl(answers)) == 1

    # 원래 파일을 되돌리면 이어서 실행한다.
    parent.write_text(first, encoding="utf-8")
    execute([answer("둘째 답변")], "--qid", "V1-N-01", "--resume")
    assert len(read_jsonl(answers)) == 2


def test_summarize_needs_no_question_file_option(data_dir):
    execute([answer("첫 답변")], "--qid", "V1-F-01")

    code, llm = execute([], "--summarize", questions=None)

    assert (code, llm.calls) == (0, [])


def test_cancel_writes_nothing(data_dir):
    llm = ScriptedChatModel(responses=[])
    args = _build_parser().parse_args(["--run", RUN, "--questions", str(questions_file(V1_FILE)), "--qid", "V1-F-01"])

    assert asyncio.run(run(args, input_fn=lambda _: "n", llm=llm, retriever=SampleRetriever())) == 0
    assert not run_paths(data_dir, RUN, "agent").dir.exists()
    assert llm.calls == []


def test_parser_rejects_limit_with_qid():
    with pytest.raises(SystemExit):
        _build_parser().parse_args(["--run", "x", "--limit", "5", "--qid", "V1-F-01"])
    assert isinstance(_build_parser().parse_args(["--run", "x"]), argparse.Namespace)
