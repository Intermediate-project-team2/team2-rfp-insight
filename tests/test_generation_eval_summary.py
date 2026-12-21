"""요약(summary.json)과 실패 목록(failures.md) 테스트. 자료는 모두 지어낸 값이다."""

import json

import pytest

from evaluation.generation.files import load_questions
from evaluation.generation.runner import answer_fingerprint, question_fingerprint
from evaluation.generation.schema import Context, Judgment, RunInfo
from evaluation.generation.scoring import accuracy_score, is_success
from evaluation.generation.summary import summarize, write_failures, write_summary
from generation_eval_helpers import V1_PATH, make_answer, make_config, make_question, make_verdict

RUN_INFO = RunInfo(run_id="exp-001", created_at="2026-12-18T10:00:00", question_set="V1",
                   context_mode="retrieved", changed="처음 실행",
                   raw={"run_id": "exp-001", "created_at": "2026-12-18T10:00:00", "question_set": "V1",
                        "context_mode": "retrieved", "changed": "처음 실행", "top_k": 5})
CONFIG = make_config()

NO_ANSWER = dict(expected_behavior="no_answer", answerable="no", category="not_in_document")


def judged(question, verdict=None, status="scored", cost=0.001, overridden=False, answer=None):
    """문항과 채점 모델 응답으로 Judgment를 만든다. 점수와 성공은 scoring.py로 계산한다.

    answer: 이 판정이 채점한 답변. 주지 않으면 answers_for가 만드는 기본 답변이다(그래야 요약에 쓰인다).
    """
    if status == "scored":
        verdict = verdict or make_verdict(faithful=None if question.expected_behavior == "no_answer" else True,
                                          context_kept=True if question.history else None,
                                          refused=question.expected_behavior == "no_answer",
                                          matched_key_facts=list(range(1, len(question.key_facts) + 1)))
        accuracy = accuracy_score(question, verdict)
        success = is_success(question, verdict, accuracy)
    elif status == "generation_error":
        verdict, accuracy, success = None, (None if question.expected_behavior == "no_answer" else 0), False
    else:  # unscored
        verdict, accuracy, success = None, None, None
    return Judgment(qid=question.qid, category=question.category, expected_behavior=question.expected_behavior,
                    status=status, verdict=verdict, overridden=overridden, accuracy=accuracy, success=success,
                    unscored_reason="채점 모델 응답 형식 오류" if status == "unscored" else None,
                    judge_model="gpt-6.1-terra", judge_prompt_version="judge-v1", judge_reasoning_effort="low",
                    judge_input_tokens=100, judge_output_tokens=20, judge_cost_usd=cost,
                    scored_at="2026-12-18T10:00:00", question_sha=question_fingerprint(question),
                    answer_sha=answer_fingerprint(answer or make_answer(qid=question.qid)))


def by_qid(items):
    return {item.qid: item for item in items}


def answers_for(questions, **overrides):
    return {qid: make_answer(qid=qid, **overrides) for qid in questions}


# --- V1 분모 ---

def test_v1_denominators():
    qs = load_questions(V1_PATH)
    s = summarize(RUN_INFO, qs, answers_for(qs), by_qid(judged(q) for q in qs.values()), CONFIG)
    assert s["denominators"] == {"accuracy": 42, "faithfulness": 42, "correct_refusal": 8,
                                 "wrong_refusal": 42, "context_kept": 10}
    assert s["v1_ready"] is True
    assert s["counts"]["questions"] == 50 and s["counts"]["scored"] == 50
    assert s["success_by_category"]["simple_fact"] == {"success": 10, "total": 10, "unscored": 0}
    assert list(s["success_by_category"]) == ["simple_fact", "single_document", "multi_document",
                                              "not_in_document", "follow_up"]
    # 모든 문항을 맞힌 경우
    assert s["metrics"] == {"accuracy_pct": 100.0, "faithfulness_pct": 100.0, "correct_refusal_pct": 100.0,
                            "wrong_refusal_pct": 0.0, "context_kept_pct": 100.0}


# --- 지표 계산 ---

def test_metrics_values():
    a = make_question(qid="T-F-01", key_facts=("a", "b"))
    b = make_question(qid="T-F-02", key_facts=("a", "b"))
    n1 = make_question(qid="T-N-01", **NO_ANSWER)
    n2 = make_question(qid="T-N-02", **NO_ANSWER)
    qs = {q.qid: q for q in (a, b, n1, n2)}
    js = by_qid([
        judged(a, make_verdict(matched_key_facts=[1, 2])),                  # 2점
        judged(b, make_verdict(matched_key_facts=[1])),                     # 1점
        judged(n1, make_verdict(refused=True, faithful=None)),              # 올바른 거절
        judged(n2, make_verdict(refused=False, faithful=None)),             # 거절 안 함
    ])
    s = summarize(RUN_INFO, qs, answers_for(qs), js, CONFIG)
    assert s["metrics"]["accuracy_pct"] == 75.0        # (2 + 1) ÷ (2 × 2)
    assert s["metrics"]["correct_refusal_pct"] == 50.0
    assert s["metrics"]["faithfulness_pct"] == 100.0
    assert s["metrics"]["wrong_refusal_pct"] == 0.0
    assert s["metrics"]["context_kept_pct"] is None    # follow_up 문항이 없으면 null
    assert s["denominators"]["context_kept"] == 0


def test_wrong_refusal_and_unfaithful_counted():
    a = make_question(qid="T-F-01")
    b = make_question(qid="T-F-02")
    qs = {"T-F-01": a, "T-F-02": b}
    js = by_qid([judged(a, make_verdict(refused=True, matched_key_facts=[])),
                 judged(b, make_verdict(faithful=False, unsupported_claims=["x"]))])
    s = summarize(RUN_INFO, qs, answers_for(qs), js, CONFIG)
    assert s["metrics"]["wrong_refusal_pct"] == 50.0 and s["metrics"]["faithfulness_pct"] == 50.0


def test_percent_rounded_to_one_decimal():
    qs = {f"T-F-0{i}": make_question(qid=f"T-F-0{i}") for i in range(1, 4)}
    js = by_qid([judged(qs["T-F-01"]), judged(qs["T-F-02"], make_verdict(matched_key_facts=[])),
                 judged(qs["T-F-03"], make_verdict(matched_key_facts=[]))])
    assert summarize(RUN_INFO, qs, answers_for(qs), js, CONFIG)["metrics"]["accuracy_pct"] == 33.3


def test_context_kept_metric():
    hist = ({"role": "user", "content": "x"},)
    c1 = make_question(qid="T-C-01", category="follow_up", history=hist)
    c2 = make_question(qid="T-C-02", category="follow_up", history=hist)
    qs = {"T-C-01": c1, "T-C-02": c2}
    js = by_qid([judged(c1, make_verdict(context_kept=True)), judged(c2, make_verdict(context_kept=False))])
    s = summarize(RUN_INFO, qs, answers_for(qs), js, CONFIG)
    assert s["metrics"]["context_kept_pct"] == 50.0
    assert s["success_by_category"]["follow_up"]["success"] == 1


# --- 상태별 처리 ---

def test_generation_error_counts_as_failure_in_denominator():
    a = make_question(qid="T-F-01")
    b = make_question(qid="T-F-02")
    qs = {"T-F-01": a, "T-F-02": b}
    answers = {"T-F-01": make_answer(qid="T-F-01"), "T-F-02": make_answer(qid="T-F-02", answer=None, error="timeout")}
    js = by_qid([judged(a), judged(b, status="generation_error")])
    s = summarize(RUN_INFO, qs, answers, js, CONFIG)
    assert s["denominators"]["accuracy"] == 2 and s["counts"]["generation_error"] == 1
    assert s["success_by_category"]["simple_fact"]["success"] == 1
    assert s["metrics"]["accuracy_pct"] == 50.0 and s["metrics"]["faithfulness_pct"] == 50.0
    assert s["v1_ready"] is True


def test_generation_error_on_no_answer_is_not_correct_refusal():
    n = make_question(qid="T-N-01", **NO_ANSWER)
    qs = {"T-N-01": n}
    s = summarize(RUN_INFO, qs, {"T-N-01": make_answer(qid="T-N-01", answer=None, error="x")},
                  by_qid([judged(n, status="generation_error")]), CONFIG)
    assert s["metrics"]["correct_refusal_pct"] == 0.0


def test_unscored_excluded_and_not_ready():
    a = make_question(qid="T-F-01")
    b = make_question(qid="T-F-02")
    qs = {"T-F-01": a, "T-F-02": b}
    s = summarize(RUN_INFO, qs, answers_for(qs), by_qid([judged(a), judged(b, status="unscored")]), CONFIG)
    assert s["denominators"]["accuracy"] == 1 and s["v1_ready"] is False
    assert s["counts"]["unscored"] == 1
    assert s["success_by_category"]["simple_fact"] == {"success": 1, "total": 2, "unscored": 1}


def test_answer_missing_from_file_is_counted_and_not_ready():
    # 답변 파일에 없는 문항은 생성 실패로 채점되지만, 따로 세고 V1 판정은 보류한다.
    # 예: --limit 5로 만든 답변 파일을 50문항 질문셋으로 채점하면 45문항이 빠진다(불완전한 실행)
    a = make_question(qid="T-F-01")
    b = make_question(qid="T-F-02")
    qs = {"T-F-01": a, "T-F-02": b}
    answers = {"T-F-01": make_answer(qid="T-F-01"),
               "T-F-02": make_answer(qid="T-F-02", answer=None, contexts=(), error="답변 파일에 없음", missing=True)}
    s = summarize(RUN_INFO, qs, answers, by_qid([judged(a), judged(b, status="generation_error")]), CONFIG)
    assert s["counts"]["missing_answer"] == 1
    assert s["counts"]["generation_error"] == 1  # 생성 실패로도 그대로 센다
    assert s["v1_ready"] is False


def test_generation_error_in_file_is_not_missing_answer():
    # 파일에 있는 생성 실패 줄은 정상적으로 끝난 실행의 일부이므로 판정을 막지 않는다
    a = make_question(qid="T-F-01")
    qs = {"T-F-01": a}
    s = summarize(RUN_INFO, qs, answers_for(qs, answer=None, error="timeout"),
                  by_qid([judged(a, status="generation_error")]), CONFIG)
    assert s["counts"]["missing_answer"] == 0 and s["v1_ready"] is True


def test_judgment_for_changed_question_is_not_used():
    # 정답셋을 고친 뒤 다시 채점하지 않은 결과(--no-call, 비용 상한 등)는 옛 기준의 점수이므로 요약에 쓰지 않는다.
    # 그 문항은 "아직 채점 안 함"으로 세고 V1 판정은 보류한다
    a = make_question(qid="T-F-01")
    b = make_question(qid="T-F-02")
    qs = {"T-F-01": a, "T-F-02": b}
    changed_b = make_question(qid="T-F-02", key_facts=("사업 기간 8개월", "착수일", "종료일"))
    s = summarize(RUN_INFO, {**qs, "T-F-02": changed_b}, answers_for(qs), by_qid([judged(a), judged(b)]), CONFIG)
    assert s["counts"]["scored"] == 1 and s["counts"]["not_scored_yet"] == 1
    assert s["success_by_category"]["simple_fact"] == {"success": 1, "total": 2, "unscored": 1}
    assert s["v1_ready"] is False


def test_failures_md_does_not_use_judgment_for_changed_question(tmp_path):
    # 옛 기준의 판정을 failures.md에 쓰면 matched_key_facts 번호가 새 key_facts의 다른 항목을 가리킨다.
    # 요약과 똑같이 "아직 채점 안 함"으로 적는다
    old_q = make_question(qid="T-F-01", key_facts=("사업 기간 8개월",))
    new_q = make_question(qid="T-F-01", key_facts=("착수일", "사업 기간 8개월"))
    stale = judged(old_q, verdict=make_verdict(matched_key_facts=[1], reason="옛 기준 이유"))
    path = tmp_path / "failures.md"
    write_failures(path, {"T-F-01": new_q}, answers_for({"T-F-01": new_q}), by_qid([stale]))
    text = path.read_text(encoding="utf-8")
    assert "T-F-01" in text and "아직 채점 안 함" in text
    assert "옛 기준 이유" not in text and "빠진 key_facts" not in text


# --- 지금 입력(답변·overrides)과 맞지 않는 판정 (PR #17 3차 리뷰 1번) ---
# --no-call이나 비용 상한으로 다시 채점하지 못한 문항은 옛 판정이 남는다. 요약은 그 판정을 쓰지 않고
# "아직 채점 안 함"으로 세어 V1 판정을 보류한다(오류 없이 틀린 숫자가 나오지 않게).

def test_judgment_from_removed_override_is_not_used():
    a = make_question(qid="T-F-01")
    qs = {"T-F-01": a}
    s = summarize(RUN_INFO, qs, answers_for(qs), by_qid([judged(a, overridden=True)]), CONFIG, overrides={})
    assert s["counts"]["overridden"] == 0 and s["counts"]["not_scored_yet"] == 1 and s["v1_ready"] is False


def test_generation_error_after_answer_regenerated_is_not_used():
    a = make_question(qid="T-F-01")
    qs = {"T-F-01": a}
    s = summarize(RUN_INFO, qs, answers_for(qs), by_qid([judged(a, status="generation_error")]), CONFIG)
    assert s["counts"]["generation_error"] == 0 and s["counts"]["not_scored_yet"] == 1
    assert s["v1_ready"] is False


def test_judgment_for_changed_answer_is_not_used():
    a = make_question(qid="T-F-01")
    qs = {"T-F-01": a}
    s = summarize(RUN_INFO, qs, answers_for(qs, answer="새로 만든 답변"), by_qid([judged(a)]), CONFIG)
    assert s["counts"]["scored"] == 0 and s["counts"]["not_scored_yet"] == 1 and s["v1_ready"] is False


def test_override_not_yet_written_is_not_mixed_with_model_judgment():
    # overrides.jsonl에 새로 넣었지만 아직 judgments.jsonl에 반영되지 않은 문항은 채점 모델 판정을 쓰지 않는다
    a = make_question(qid="T-F-01")
    qs = {"T-F-01": a}
    s = summarize(RUN_INFO, qs, answers_for(qs), by_qid([judged(a)]), CONFIG, overrides={"T-F-01": make_verdict()})
    assert s["counts"]["not_scored_yet"] == 1


def test_failures_md_does_not_use_judgment_from_removed_override(tmp_path):
    a = make_question(qid="T-F-01")
    stale = judged(a, verdict=make_verdict(matched_key_facts=[], reason="지운 사람 판정"), overridden=True)
    path = tmp_path / "failures.md"
    write_failures(path, {"T-F-01": a}, answers_for({"T-F-01": a}), by_qid([stale]), overrides={})
    text = path.read_text(encoding="utf-8")
    assert "아직 채점 안 함" in text and "지운 사람 판정" not in text


def test_question_set_fingerprint_does_not_depend_on_order():
    # 질문셋 파일에서 문항 순서만 바꾼 것은 같은 질문셋이다
    a = make_question(qid="T-F-01")
    b = make_question(qid="T-F-02")
    forward = summarize(RUN_INFO, {"T-F-01": a, "T-F-02": b}, answers_for({"T-F-01": a, "T-F-02": b}), {}, CONFIG)
    backward = summarize(RUN_INFO, {"T-F-02": b, "T-F-01": a}, answers_for({"T-F-01": a, "T-F-02": b}), {}, CONFIG)
    assert forward["question_set_sha"] == backward["question_set_sha"]


def test_summary_records_question_set_fingerprint():
    # 질문셋 이름(V1)이 같아도 내용이 바뀌면 지문이 달라진다. compare가 이 값으로 실행을 나눈다
    a = make_question(qid="T-F-01")
    qs = {"T-F-01": a}
    before = summarize(RUN_INFO, qs, answers_for(qs), by_qid([judged(a)]), CONFIG)
    changed = make_question(qid="T-F-01", min_key_facts=1)
    after = summarize(RUN_INFO, {"T-F-01": changed}, answers_for(qs), by_qid([judged(changed)]), CONFIG)
    assert len(before["question_set_sha"]) == 16
    assert before["question_set_sha"] != after["question_set_sha"]
    assert before["question_set_sha"] == summarize(RUN_INFO, qs, answers_for(qs), {}, CONFIG)["question_set_sha"]


def test_missing_judgment_is_not_scored_yet():
    a = make_question(qid="T-F-01")
    b = make_question(qid="T-F-02")
    qs = {"T-F-01": a, "T-F-02": b}
    s = summarize(RUN_INFO, qs, answers_for(qs), by_qid([judged(a)]), CONFIG)
    assert s["counts"]["not_scored_yet"] == 1 and s["v1_ready"] is False
    assert s["success_by_category"]["simple_fact"]["unscored"] == 1


def test_counts_overridden():
    a = make_question(qid="T-F-01")
    qs = {"T-F-01": a}
    s = summarize(RUN_INFO, qs, answers_for(qs), by_qid([judged(a, overridden=True)]), CONFIG,
                  overrides={"T-F-01": make_verdict()})
    assert s["counts"]["overridden"] == 1 and s["counts"]["scored"] == 1


def test_empty_judgments_give_null_metrics():
    qs = {"T-F-01": make_question(qid="T-F-01")}
    s = summarize(RUN_INFO, qs, answers_for(qs), {}, CONFIG)
    assert s["metrics"]["accuracy_pct"] is None and s["denominators"]["accuracy"] == 0


# --- 응답 시간, 토큰, 비용 ---

def test_summarize_tolerates_missing_latency_and_tokens():
    qs = {"T-F-01": make_question(qid="T-F-01")}
    answers = answers_for(qs, latency_sec=None, input_tokens=None, output_tokens=None)
    s = summarize(RUN_INFO, qs, answers, by_qid([judged(qs["T-F-01"])]), CONFIG)
    assert s["latency_sec"] == {"median": None, "max": None} and s["cost_usd"]["generation"] is None
    assert s["tokens"] == {"input_mean": None, "output_mean": None}


def test_latency_median_and_max():
    qs = {f"T-F-0{i}": make_question(qid=f"T-F-0{i}") for i in range(1, 4)}
    answers = {qid: make_answer(qid=qid, latency_sec=t) for qid, t in zip(qs, (1.0, 2.0, 5.0))}
    s = summarize(RUN_INFO, qs, answers, by_qid(judged(q) for q in qs.values()), CONFIG)
    assert s["latency_sec"] == {"median": 2.0, "max": 5.0}


def test_latency_and_tokens_skip_generation_errors():
    qs = {"T-F-01": make_question(qid="T-F-01"), "T-F-02": make_question(qid="T-F-02")}
    answers = {"T-F-01": make_answer(qid="T-F-01", latency_sec=2.0, input_tokens=100, output_tokens=10),
               "T-F-02": make_answer(qid="T-F-02", answer=None, error="timeout", latency_sec=120.0,
                                     input_tokens=900, output_tokens=0)}
    s = summarize(RUN_INFO, qs, answers, {}, CONFIG)
    assert s["latency_sec"] == {"median": 2.0, "max": 2.0}
    assert s["tokens"] == {"input_mean": 100.0, "output_mean": 10.0}


def test_generation_cost_uses_known_price_only():
    qs = {"T-F-01": make_question(qid="T-F-01")}
    # make_config에서 gpt-6-luna의 단가는 모름(None) → 생성 비용 null
    assert summarize(RUN_INFO, qs, answers_for(qs), {}, CONFIG)["cost_usd"]["generation"] is None
    # 단가를 아는 모델이면 (100 × $1 + 20 × $5) / 1,000,000
    answers = answers_for(qs, model="gpt-6.1-terra")
    s = summarize(RUN_INFO, qs, answers, {}, CONFIG)
    assert s["cost_usd"]["generation"] == pytest.approx(0.0002)
    assert s["prices"]["generation"] == {"input": 1.0, "output": 5.0}


def test_judge_cost_is_sum():
    qs = {"T-F-01": make_question(qid="T-F-01"), "T-F-02": make_question(qid="T-F-02")}
    js = by_qid([judged(qs["T-F-01"], cost=0.25), judged(qs["T-F-02"], cost=0.5)])
    assert summarize(RUN_INFO, qs, answers_for(qs), js, CONFIG)["cost_usd"]["judge"] == pytest.approx(0.75)


# --- 설정 기록, 비밀 유지 ---

def test_summary_records_run_and_judge_settings():
    qs = {"T-F-01": make_question(qid="T-F-01")}
    s = summarize(RUN_INFO, qs, answers_for(qs), {}, CONFIG)
    assert (s["run_id"], s["created_at"], s["changed"], s["question_set"], s["context_mode"]) == \
        ("exp-001", "2026-12-18T10:00:00", "처음 실행", "V1", "retrieved")
    assert s["run_info"]["top_k"] == 5
    assert s["judge"] == {"model": "gpt-6.1-terra", "reasoning_effort": "low", "temperature": None,
                          "prompt_version": "judge-v1"}
    assert s["prices"]["checked_at"] is None and s["prices"]["judge"] == {"input": 1.0, "output": 5.0}


def test_summary_has_no_text():
    q = make_question(qid="T-F-01", question="비밀문구 질문", reference_answer="비밀문구 모범답안",
                      key_facts=("비밀문구 사실",), must_not=("비밀문구 금지",))
    qs = {"T-F-01": q}
    answers = {"T-F-01": make_answer(answer="비밀문구 답변", contexts=(Context("D#1", "D", "비밀문구 근거"),))}
    js = by_qid([judged(q, make_verdict(reason="비밀문구 이유", faithful=False, unsupported_claims=["비밀문구 주장"]))])
    s = summarize(RUN_INFO, qs, answers, js, CONFIG)
    assert "비밀문구" not in json.dumps(s, ensure_ascii=False)


def test_write_summary_is_readable_json(tmp_path):
    qs = {"T-F-01": make_question(qid="T-F-01")}
    s = summarize(RUN_INFO, qs, answers_for(qs), {}, CONFIG)
    write_summary(tmp_path / "summary.json", s)
    text = (tmp_path / "summary.json").read_text(encoding="utf-8")
    assert json.loads(text) == s and "처음 실행" in text and '\n  "run_id"' in text  # 한글 그대로, 들여쓰기 2


# --- 실패 목록 ---

def failure_fixture():
    ok = make_question(qid="T-F-01")
    bad = make_question(qid="T-F-02", question="예산은 얼마인가?", key_facts=("예산 5천만 원", "부가세 포함"))
    err = make_question(qid="T-F-03")
    uns = make_question(qid="T-F-04")
    todo = make_question(qid="T-F-05")
    qs = {q.qid: q for q in (ok, bad, err, uns, todo)}
    answers = {**answers_for(qs), "T-F-02": make_answer(qid="T-F-02", answer="예산은 1억 원입니다."),
               "T-F-03": make_answer(qid="T-F-03", answer=None, error="timeout")}
    js = by_qid([judged(ok),
                 judged(bad, make_verdict(reason="금액이 다릅니다.", matched_key_facts=[2], faithful=False,
                                          unsupported_claims=["1억 원"]), answer=answers["T-F-02"]),
                 judged(err, status="generation_error"),
                 judged(uns, status="unscored")])
    return qs, answers, js


def test_failures_lists_only_failed(tmp_path):
    qs, answers, js = failure_fixture()
    write_failures(tmp_path / "failures.md", qs, answers, js)
    text = (tmp_path / "failures.md").read_text(encoding="utf-8")
    assert "T-F-02" in text and "T-F-01" not in text  # T-F-01 성공, T-F-02 실패
    # 생성 실패, 채점 못 함, 아직 채점 안 한 문항도 적는다(질문셋 순서)
    assert text.index("T-F-02") < text.index("T-F-03") < text.index("T-F-04") < text.index("T-F-05")


def test_failures_show_details(tmp_path):
    qs, answers, js = failure_fixture()
    write_failures(tmp_path / "failures.md", qs, answers, js)
    text = (tmp_path / "failures.md").read_text(encoding="utf-8")
    assert "예산은 얼마인가?" in text and "예산은 1억 원입니다." in text and "금액이 다릅니다." in text
    assert "예산 5천만 원" in text           # 빠진 key_facts
    assert "1억 원" in text                  # unsupported_claims
    assert "timeout" in text                 # 생성 실패 이유
    assert "채점 모델 응답 형식 오류" in text  # 채점 못 한 이유
    assert "**채점 모델 판단 이유**: 금액이 다릅니다." in text  # 채점 모델이 적은 이유


def test_failures_file_when_all_succeed(tmp_path):
    q = make_question(qid="T-F-01")
    qs = {"T-F-01": q}
    write_failures(tmp_path / "failures.md", qs, answers_for(qs), by_qid([judged(q)]))
    assert "T-F-01" not in (tmp_path / "failures.md").read_text(encoding="utf-8")


def test_judge_cost_can_be_given_from_file_total():
    # 명령(score)은 judgments.jsonl 전체(다시 채점한 줄, 백업 포함)의 합계를 넘긴다
    qs = {"T-F-01": make_question(qid="T-F-01")}
    s = summarize(RUN_INFO, qs, answers_for(qs), by_qid([judged(qs["T-F-01"], cost=0.25)]), CONFIG,
                  judge_cost_usd=0.75)
    assert s["cost_usd"]["judge"] == pytest.approx(0.75)
