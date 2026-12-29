"""답변 파일, 실험 설정, 사람이 고친 값, 채점 결과 파일 읽기 테스트. 자료는 모두 지어낸 값이다."""

import json

import pytest

from evaluation.generation.files import (
    spent_judge_cost,
    append_jsonl,
    load_answers,
    load_judgments,
    load_overrides,
    load_run_info,
    read_jsonl,
    run_paths,
)
from evaluation.generation.schema import Context, EvalInputError, Judgment
from generation_eval_helpers import make_question, make_verdict

Q1 = make_question(qid="T-F-01")
Q2 = make_question(qid="T-F-02")
QS = {"T-F-01": Q1, "T-F-02": Q2}


def answer_line(qid="T-F-01", **overrides):
    line = {
        "qid": qid,
        "answer": "사업 기간은 8개월입니다.",
        "contexts": [{"chunk_id": "D001#0001", "doc_id": "D001", "text": "사업기간: 8개월"}],
        "model": "gpt-6-luna",
        "latency_sec": 2.5,
        "input_tokens": 300,
        "output_tokens": 40,
        "error": None,
    }
    line.update(overrides)
    return line


def write_lines(path, lines):
    path.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n", encoding="utf-8")
    return path


def judgment_dict(qid="T-F-01", **overrides):
    j = Judgment(qid=qid, category="simple_fact", expected_behavior="answer", status="scored",
                 verdict=make_verdict(), overridden=False, accuracy=2, success=True, unscored_reason=None,
                 judge_model="gpt-6.1-terra", judge_prompt_version="judge-v1", judge_reasoning_effort="low",
                 judge_input_tokens=10, judge_output_tokens=5, judge_cost_usd=0.001,
                 scored_at="2026-12-19T10:00:00").to_dict()
    j.update(overrides)
    return j


# --- 공통 ---

def test_run_paths_layout(tmp_path):
    p = run_paths(tmp_path, "exp-001")
    assert p.dir == tmp_path / "runs" / "exp-001" / "generation"
    assert (p.answers.name, p.run_info.name, p.judgments.name) == ("answers.jsonl", "run_info.json", "judgments.jsonl")
    assert (p.overrides.name, p.failures.name, p.summary.name) == ("overrides.jsonl", "failures.md", "summary.json")


def test_read_jsonl_skips_blank_lines_and_names_bad_line(tmp_path):
    path = tmp_path / "x.jsonl"
    path.write_text('{"a": 1}\n\n{"a": 2}\n', encoding="utf-8")
    assert read_jsonl(path) == [{"a": 1}, {"a": 2}]
    path.write_text('{"a": 1}\n{oops\n', encoding="utf-8")
    with pytest.raises(EvalInputError, match="2번째 줄"):
        read_jsonl(path)


def test_append_jsonl_keeps_korean(tmp_path):
    path = tmp_path / "x.jsonl"
    append_jsonl(path, {"a": "한글"})
    append_jsonl(path, {"a": "둘"})
    assert path.read_text(encoding="utf-8") == '{"a": "한글"}\n{"a": "둘"}\n'


# --- 답변 파일 ---

def test_load_answers_reads_fields(tmp_path):
    path = write_lines(tmp_path / "answers.jsonl", [answer_line(), answer_line("T-F-02")])
    answers, warnings = load_answers(path, QS)
    a = answers["T-F-01"]
    assert a.answer == "사업 기간은 8개월입니다."
    assert a.contexts == (Context("D001#0001", "D001", "사업기간: 8개월"),)
    assert (a.model, a.latency_sec, a.input_tokens, a.output_tokens, a.error) == ("gpt-6-luna", 2.5, 300, 40, None)
    assert warnings == []


def test_load_answers_keeps_question_set_order(tmp_path):
    path = write_lines(tmp_path / "answers.jsonl", [answer_line("T-F-02"), answer_line("T-F-01")])
    answers, _ = load_answers(path, QS)
    assert list(answers) == ["T-F-01", "T-F-02"]


def test_load_answers_optional_fields_default_to_none(tmp_path):
    line = answer_line()
    for name in ("model", "latency_sec", "input_tokens", "output_tokens"):
        del line[name]
    answers, _ = load_answers(write_lines(tmp_path / "answers.jsonl", [line, answer_line("T-F-02")]), QS)
    a = answers["T-F-01"]
    assert (a.model, a.latency_sec, a.input_tokens, a.output_tokens) == (None, None, None, None)


def test_load_answers_unknown_qid_is_error(tmp_path):
    path = write_lines(tmp_path / "answers.jsonl", [answer_line("T-X-99")])
    with pytest.raises(EvalInputError, match="T-X-99"):
        load_answers(path, QS)


def test_load_answers_duplicate_qid_is_error(tmp_path):
    path = write_lines(tmp_path / "answers.jsonl", [answer_line(), answer_line()])
    with pytest.raises(EvalInputError, match="T-F-01"):
        load_answers(path, QS)


def test_load_answers_missing_field_names_line(tmp_path):
    bad = answer_line("T-F-02")
    del bad["contexts"]
    path = write_lines(tmp_path / "answers.jsonl", [answer_line(), bad])
    with pytest.raises(EvalInputError, match="2번째 줄.*contexts"):
        load_answers(path, QS)


def test_load_answers_context_without_text_is_error(tmp_path):
    path = write_lines(tmp_path / "answers.jsonl", [answer_line(contexts=[{"chunk_id": None, "doc_id": "D001"}])])
    with pytest.raises(EvalInputError, match="1번째 줄"):
        load_answers(path, QS)


def test_load_answers_error_message_has_no_answer_text(tmp_path):
    bad = answer_line(answer="비밀문구가 든 답변")
    del bad["error"]
    path = write_lines(tmp_path / "answers.jsonl", [bad])
    with pytest.raises(EvalInputError) as info:
        load_answers(path, QS)
    assert "비밀문구" not in str(info.value)


def test_load_answers_missing_question_becomes_generation_error(tmp_path):
    path = write_lines(tmp_path / "answers.jsonl", [answer_line()])
    answers, warnings = load_answers(path, QS)
    assert answers["T-F-02"].error == "답변 파일에 없음"
    assert answers["T-F-02"].answer is None and answers["T-F-02"].contexts == ()
    assert any("T-F-02" in w for w in warnings)
    # 파일에 없어서 채운 문항인지 표시가 남는다(요약에서 따로 세려고). 파일에 있던 문항은 False
    assert answers["T-F-02"].missing is True
    assert answers["T-F-01"].missing is False


def test_load_answers_error_line_is_not_missing(tmp_path):
    # 파일에 있는데 생성에 실패한 줄(error가 있음)은 "파일에 없음"이 아니다
    path = write_lines(tmp_path / "answers.jsonl",
                       [answer_line(), answer_line(qid="T-F-02", answer=None, error="timeout")])
    answers, _ = load_answers(path, QS)
    assert answers["T-F-02"].error == "timeout" and answers["T-F-02"].missing is False


def test_load_answers_null_answer_without_error_gets_message(tmp_path):
    path = write_lines(tmp_path / "answers.jsonl", [answer_line(answer=None), answer_line("T-F-02")])
    answers, _ = load_answers(path, QS)
    assert answers["T-F-01"].error == "답변이 비어 있음"


def test_load_answers_accepts_bom(tmp_path):
    line = answer_line()
    path = tmp_path / "answers.jsonl"
    path.write_bytes(b"\xef\xbb\xbf" + json.dumps(line, ensure_ascii=False).encode("utf-8"))
    answers, _ = load_answers(path, QS)
    assert answers["T-F-01"].answer == line["answer"]


def test_load_answers_missing_file_is_error(tmp_path):
    with pytest.raises(EvalInputError, match="answers.jsonl"):
        load_answers(tmp_path / "answers.jsonl", QS)


# --- 실험 설정 ---

RUN_INFO = {"run_id": "exp-001", "created_at": "2026-12-19T14:00:00", "question_set": "V1",
            "context_mode": "retrieved", "changed": "첫 기준 실험", "generation": {"temperature": 0}}


def test_load_run_info_reads_required_and_keeps_raw(tmp_path):
    path = tmp_path / "run_info.json"
    path.write_text(json.dumps(RUN_INFO, ensure_ascii=False), encoding="utf-8")
    info = load_run_info(path)
    assert (info.run_id, info.question_set, info.context_mode, info.changed) == ("exp-001", "V1", "retrieved", "첫 기준 실험")
    assert info.raw["generation"] == {"temperature": 0}


def test_load_run_info_requires_fields(tmp_path):
    path = tmp_path / "run_info.json"
    path.write_text(json.dumps({k: v for k, v in RUN_INFO.items() if k != "changed"}), encoding="utf-8")
    with pytest.raises(EvalInputError, match="changed"):
        load_run_info(path)


def test_load_run_info_rejects_unknown_context_mode(tmp_path):
    path = tmp_path / "run_info.json"
    path.write_text(json.dumps({**RUN_INFO, "context_mode": "oracle"}), encoding="utf-8")
    with pytest.raises(EvalInputError, match="context_mode"):
        load_run_info(path)


# --- 사람이 고친 값 ---

OVERRIDE = {"qid": "T-F-01", "refused": False, "must_not_hit": False, "matched_key_facts": [1],
            "faithful": True, "context_kept": None, "by": "재원", "note": "채점 모델 JSON 오류 2회"}


def test_load_overrides_missing_file_is_empty(tmp_path):
    assert load_overrides(tmp_path / "overrides.jsonl", QS) == {}


def test_load_overrides_fills_defaults(tmp_path):
    path = write_lines(tmp_path / "overrides.jsonl", [OVERRIDE])
    v = load_overrides(path, QS)["T-F-01"]
    assert v.reason == "사람이 고침" and v.unsupported_claims == [] and v.matched_key_facts == [1]


def test_load_overrides_reads_asked_user_and_defaults_to_false(tmp_path):
    # 예전 overrides.jsonl에는 asked_user가 없다
    assert load_overrides(write_lines(tmp_path / "old.jsonl", [OVERRIDE]), QS)["T-F-01"].asked_user is False
    path = write_lines(tmp_path / "overrides.jsonl", [{**OVERRIDE, "asked_user": True}])
    assert load_overrides(path, QS)["T-F-01"].asked_user is True


def test_load_overrides_unknown_qid_is_error(tmp_path):
    path = write_lines(tmp_path / "overrides.jsonl", [{**OVERRIDE, "qid": "T-X-99"}])
    with pytest.raises(EvalInputError, match="T-X-99"):
        load_overrides(path, QS)


def test_load_overrides_duplicate_qid_is_error(tmp_path):
    path = write_lines(tmp_path / "overrides.jsonl", [OVERRIDE, OVERRIDE])
    with pytest.raises(EvalInputError):
        load_overrides(path, QS)


def test_load_overrides_missing_required_field_is_error(tmp_path):
    path = write_lines(tmp_path / "overrides.jsonl", [{k: v for k, v in OVERRIDE.items() if k != "faithful"}])
    with pytest.raises(EvalInputError, match="faithful"):
        load_overrides(path, QS)


# --- 채점 결과 ---

def test_load_judgments_missing_file_is_empty(tmp_path):
    assert load_judgments(tmp_path / "judgments.jsonl") == ({}, [])


def test_load_judgments_last_line_wins(tmp_path):
    path = write_lines(tmp_path / "judgments.jsonl",
                       [judgment_dict(status="unscored", verdict=None, accuracy=None, success=None,
                                      unscored_reason="채점 모델 응답 형식 오류"),
                        judgment_dict()])
    judgments, warnings = load_judgments(path)
    assert judgments["T-F-01"].status == "scored" and warnings == []


def test_load_judgments_ignores_broken_last_line(tmp_path):
    path = tmp_path / "judgments.jsonl"
    path.write_text(json.dumps(judgment_dict(), ensure_ascii=False) + '\n{"qid": "T-F-02", "sta', encoding="utf-8")
    judgments, warnings = load_judgments(path)
    assert list(judgments) == ["T-F-01"] and warnings


def test_load_judgments_broken_middle_line_is_error(tmp_path):
    path = tmp_path / "judgments.jsonl"
    good = json.dumps(judgment_dict(), ensure_ascii=False)
    path.write_text(good + '\n{"qid": "T-F-02", "sta\n' + good + "\n", encoding="utf-8")
    with pytest.raises(EvalInputError, match="2번째 줄"):
        load_judgments(path)


# --- 검토 후 추가: 끊긴 줄 뒤에 이어서 쓰기, 인코딩, 근거 형식 ---

def test_append_after_broken_tail_keeps_file_readable(tmp_path):
    # Ctrl+C로 마지막 줄이 반쯤 쓰인 뒤 이어서 채점해도, 새 결과가 반쪽 줄에 붙지 않아야 한다
    path = tmp_path / "judgments.jsonl"
    path.write_text(json.dumps(judgment_dict(), ensure_ascii=False) + '\n{"qid": "T-F-02", "sta', encoding="utf-8")
    append_jsonl(path, judgment_dict("T-F-02"))
    append_jsonl(path, judgment_dict("T-X-03"))
    judgments, warnings = load_judgments(path)
    assert list(judgments) == ["T-F-01", "T-F-02", "T-X-03"] and warnings == []


def test_append_after_complete_line_without_newline_keeps_it(tmp_path):
    # 편집기가 마지막 줄바꿈을 지운 경우: 멀쩡한 줄은 지우지 않고 줄바꿈만 더한다
    path = tmp_path / "judgments.jsonl"
    path.write_text(json.dumps(judgment_dict(), ensure_ascii=False), encoding="utf-8")
    append_jsonl(path, judgment_dict("T-F-02"))
    judgments, _ = load_judgments(path)
    assert list(judgments) == ["T-F-01", "T-F-02"]


def test_append_jsonl_writes_lf_only(tmp_path):
    # Windows에서도 줄바꿈을 LF(\n)로 저장한다
    path = tmp_path / "out.jsonl"
    append_jsonl(path, {"a": 1})
    append_jsonl(path, {"a": 2})
    assert path.read_bytes() == b'{"a": 1}\n{"a": 2}\n'


def test_load_answers_non_utf8_file_is_error(tmp_path):
    # Excel 등으로 저장해 cp949가 된 파일은 긴 오류 기록 대신 한 줄 안내
    path = tmp_path / "answers.jsonl"
    path.write_bytes(json.dumps(answer_line(answer="팔개월"), ensure_ascii=False).encode("cp949"))
    with pytest.raises(EvalInputError, match="UTF-8"):
        load_answers(path, QS)


def test_load_answers_context_text_must_be_string(tmp_path):
    path = write_lines(tmp_path / "answers.jsonl",
                       [answer_line(contexts=[{"chunk_id": None, "doc_id": "D001", "text": None}])])
    with pytest.raises(EvalInputError, match="1번째 줄"):
        load_answers(path, QS)


# --- 검토 3(Task 10 뒤)에서 찾은 문제 ---

def test_load_run_info_rejects_non_iso_created_at(tmp_path):
    # compare가 날짜순으로 기준 실행을 정하므로, 날짜 형식이 섞이면 판정이 조용히 틀린다
    path = tmp_path / "run_info.json"
    path.write_text(json.dumps({**RUN_INFO, "created_at": "2026/12/20 15:00"}), encoding="utf-8")
    with pytest.raises(EvalInputError, match="created_at"):
        load_run_info(path)


def test_load_run_info_accepts_full_datetime(tmp_path):
    path = tmp_path / "run_info.json"
    path.write_text(json.dumps({**RUN_INFO, "created_at": "2026-12-20T15:00:00"}), encoding="utf-8")
    assert load_run_info(path).created_at == "2026-12-20T15:00:00"


@pytest.mark.parametrize("value", [
    "2026-12-20",                  # 날짜만
    "20261220T150000",             # 구분 기호 없음
    "2026-12-20 15:00:00",         # T 대신 공백
    "2026-12-20T15:00",            # 초 없음
    "2026-12-20T15:00:00+09:00",   # 시간대 붙음
    "2026-13-01T00:00:00",         # 형식은 맞지만 없는 날짜
])
def test_load_run_info_rejects_other_datetime_forms(tmp_path, value):
    # PR #17 리뷰: compare가 created_at을 글자 그대로 정렬하므로, 형식이 하나로 정해져야 순서가 맞다
    # (예: "20261217T000000"이 "2026-12-18T10:00:00"보다 뒤로 가는 문제)
    path = tmp_path / "run_info.json"
    path.write_text(json.dumps({**RUN_INFO, "created_at": value}), encoding="utf-8")
    with pytest.raises(EvalInputError, match="created_at"):
        load_run_info(path)


def test_spent_judge_cost_counts_every_line_and_backup(tmp_path):
    # 같은 문항을 다시 채점한 줄, --rescore 백업 파일의 비용까지 모두 더한다
    paths = run_paths(tmp_path, "exp-001")
    paths.dir.mkdir(parents=True)
    line = lambda qid, cost: json.dumps({"qid": qid, "judge_cost_usd": cost}) + "\n"
    paths.judgments.write_text(line("T-F-01", 0.25) + line("T-F-01", 0.5) + '{"qid": "T-F-02", "judge_co',
                               encoding="utf-8")  # 마지막 줄은 끊김 → 무시
    (paths.dir / "judgments.20261218-100000.bak.jsonl").write_text(line("T-F-01", 0.125), encoding="utf-8")
    assert spent_judge_cost(paths) == pytest.approx(0.875)


def test_spent_judge_cost_without_file(tmp_path):
    assert spent_judge_cost(run_paths(tmp_path, "exp-001")) == 0.0


# --- 최종 검토에서 찾은 문제: 값의 종류(글자/숫자)를 검사한다 ---

@pytest.mark.parametrize("field, value, kind", [
    ("answer", ["지어낸", "답"], "글자"),
    ("error", 500, "글자"),
    ("model", {"name": "x"}, "글자"),
    ("latency_sec", "3.2초", "숫자"),
    ("latency_sec", True, "숫자"),
    ("input_tokens", "300", "정수"),
    ("output_tokens", 40.5, "정수"),
])
def test_load_answers_rejects_wrong_value_kind(tmp_path, field, value, kind):
    path = write_lines(tmp_path / "answers.jsonl", [answer_line("T-F-02"), answer_line(**{field: value})])
    with pytest.raises(EvalInputError, match=f"2번째 줄: {field}는 {kind}"):
        load_answers(path, QS)


@pytest.mark.parametrize("value", [None, 1, ["V1-F-01"]])
def test_load_answers_qid_must_be_text(tmp_path, value):
    # PR #17 리뷰: qid가 글자가 아니면 Traceback 대신 한 줄 오류로 알려 준다
    path = write_lines(tmp_path / "answers.jsonl", [answer_line(qid=value)])
    with pytest.raises(EvalInputError, match="1번째 줄: qid는 글자여야 합니다"):
        load_answers(path, QS)


def test_load_answers_accepts_integer_latency_and_null_optionals(tmp_path):
    path = write_lines(tmp_path / "answers.jsonl", [
        answer_line(latency_sec=3), answer_line("T-F-02", model=None, latency_sec=None, input_tokens=None)])
    answers, _ = load_answers(path, QS)
    assert answers["T-F-01"].latency_sec == 3 and answers["T-F-02"].input_tokens is None


def test_load_answers_wrong_kind_message_has_no_answer_text(tmp_path):
    path = write_lines(tmp_path / "answers.jsonl", [answer_line(answer=["비밀문구"])])
    with pytest.raises(EvalInputError) as info:
        load_answers(path, QS)
    assert "비밀문구" not in str(info.value)


@pytest.mark.parametrize("field", ["run_id", "created_at", "question_set", "context_mode", "changed"])
def test_load_run_info_requires_text_fields(tmp_path, field):
    path = tmp_path / "run_info.json"
    path.write_text(json.dumps({**RUN_INFO, field: ["V1"]}), encoding="utf-8")
    with pytest.raises(EvalInputError, match=f"{field}는 글자"):
        load_run_info(path)


# --- 끊긴 마지막 줄이 한글 중간에서 잘린 경우 (PR #17 3차 리뷰 3번) ---
# 판정 줄에는 채점 모델의 이유(reason)가 한글로 들어 있다. 쓰다가 멈추면 한글 한 글자(3바이트)의 중간에서 끊길 수 있고,
# 그러면 그 줄은 UTF-8로 읽히지 않는다. 파일 전체를 한 번에 읽으면 멀쩡한 줄까지 모두 읽지 못한다.

def cut_in_korean(record):
    """판정 한 줄을 한글 글자의 중간에서 자른 바이트. 줄바꿈 없이 끝난다(쓰다가 멈춘 모양)."""
    data = json.dumps(record, ensure_ascii=False).encode("utf-8")
    cut = data.index("금".encode("utf-8")) + 1  # "금" 3바이트 중 1바이트만 남긴다
    return data[:cut]


def test_load_judgments_ignores_last_line_cut_in_korean(tmp_path):
    path = tmp_path / "judgments.jsonl"
    good = json.dumps(judgment_dict(), ensure_ascii=False).encode("utf-8") + b"\n"
    path.write_bytes(good + cut_in_korean(judgment_dict("T-F-02", verdict=make_verdict(reason="금액이 다릅니다.").model_dump())))
    judgments, warnings = load_judgments(path)
    assert list(judgments) == ["T-F-01"]
    assert warnings and "마지막 줄(2번째)" in warnings[0]


def test_resume_after_last_line_cut_in_korean(tmp_path):
    # 이어서 채점하면 끊긴 줄은 지워지고 새 결과가 붙는다
    path = tmp_path / "judgments.jsonl"
    good = json.dumps(judgment_dict(), ensure_ascii=False).encode("utf-8") + b"\n"
    path.write_bytes(good + cut_in_korean(judgment_dict("T-F-02", verdict=make_verdict(reason="금액이 다릅니다.").model_dump())))
    append_jsonl(path, judgment_dict("T-F-02"))
    judgments, warnings = load_judgments(path)
    assert list(judgments) == ["T-F-01", "T-F-02"] and warnings == []


def test_load_judgments_non_utf8_middle_line_is_error(tmp_path):
    # 중간 줄이 UTF-8이 아니면 파일이 망가진 것이므로 멈추고, 몇 번째 줄인지 알려 준다
    path = tmp_path / "judgments.jsonl"
    good = json.dumps(judgment_dict(), ensure_ascii=False).encode("utf-8") + b"\n"
    path.write_bytes(good + cut_in_korean(judgment_dict("T-F-02", verdict=make_verdict(reason="금액").model_dump())) + b"\n" + good)
    with pytest.raises(EvalInputError, match="2번째 줄"):
        load_judgments(path)


def test_load_judgments_keeps_line_separator_inside_text(tmp_path):
    # 채점 모델의 이유에 U+2028(유니코드 줄 구분 문자)이 있어도 한 줄로 읽는다.
    # JSON 저장(ensure_ascii=False)은 이 글자를 그대로 쓰는데, str.splitlines()는 여기서 줄을 나눠 버린다
    path = write_lines(tmp_path / "judgments.jsonl",
                       [judgment_dict(verdict=make_verdict(reason="금액이\u2028다릅니다.").model_dump()), judgment_dict("T-F-02")])
    judgments, warnings = load_judgments(path)
    assert list(judgments) == ["T-F-01", "T-F-02"] and warnings == []
    assert judgments["T-F-01"].verdict.reason == "금액이\u2028다릅니다."


def test_spent_judge_cost_skips_line_cut_in_korean(tmp_path):
    paths = run_paths(tmp_path, "exp-001")
    paths.dir.mkdir(parents=True)
    good = json.dumps(judgment_dict(judge_cost_usd=0.25), ensure_ascii=False).encode("utf-8") + b"\n"
    paths.judgments.write_bytes(good + cut_in_korean(judgment_dict("T-F-02", verdict=make_verdict(reason="금액").model_dump())))
    assert spent_judge_cost(paths) == pytest.approx(0.25)


def test_run_question_path_looks_for_a_named_question_set_when_the_recorded_file_is_missing(tmp_path):
    from pathlib import Path

    from evaluation.generation.files import run_question_path
    from evaluation.generation.schema import RunInfo

    def info(question_set: str, path: str | None) -> RunInfo:
        raw = {"question_data": {"path": path}} if path else {}
        return RunInfo(run_id="01-baseline", created_at="2026-12-29T10:00:00", question_set=question_set,
                       context_mode="retrieved", changed="처음", raw=raw)

    standard = tmp_path / "evaluation/agent/v0/agent_v0_questions_50.json"
    standard.parent.mkdir(parents=True)
    standard.write_text("[]", encoding="utf-8")
    copy = tmp_path / "evaluation/agent/v0/copy.json"
    copy.write_text("[]", encoding="utf-8")

    # 다른 컴퓨터에서 실행해 그 컴퓨터의 절대경로가 남은 실행: 이 컴퓨터의 데이터 폴더에서 이름으로 찾는다.
    elsewhere = "/Users/someone/repo/data/evaluation/agent/v0/agent_v0_questions_50.json"
    assert run_question_path(tmp_path, info("AG-V0", elsewhere)) == standard
    # 남긴 위치에 파일이 있으면 그 파일을 쓴다.
    assert run_question_path(tmp_path, info("AG-V0", "evaluation/agent/v0/copy.json")) == copy
    # 위치를 남기지 않은 예전 실행.
    assert run_question_path(tmp_path, info("AG-V0", None)) == standard
    # 이름을 모르는 질문셋은 남긴 위치 그대로다(부르는 쪽이 파일이 없다고 알린다).
    assert run_question_path(tmp_path, info("MINE", "/nowhere/mine.json")) == Path("/nowhere/mine.json")
