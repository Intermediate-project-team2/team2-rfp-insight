"""채점 실행 흐름 테스트. 모두 가짜 채점 모델(FakeJudge)을 쓰므로 API를 부르지 않는다."""

import json
from dataclasses import replace

import pytest

from evaluation.generation.cost import Budget
from evaluation.generation.files import load_judgments, load_questions, run_paths
from evaluation.generation.judge import JudgeCallError, JudgeFatalError, JudgeResult
from evaluation.generation.runner import (
    VersionMismatchError,
    answer_fingerprint,
    calls_needed,
    changed_since_scoring,
    check_existing,
    check_overrides,
    estimate_run,
    question_fingerprint,
    score_run,
    select_qids,
)
from evaluation.generation.schema import Context, EvalInputError
from generation_eval_helpers import V1_PATH, FakeJudge, make_answer, make_config, make_question, make_verdict

# 지어낸 문항 2개와 답변
QS = {"T-F-01": make_question(qid="T-F-01"), "T-F-02": make_question(qid="T-F-02")}
ANSWERS = {qid: make_answer(qid=qid) for qid in QS}
CONFIG = make_config()


def ok_result(**verdict_overrides) -> JudgeResult:
    """정상 채점 모델 응답(입력 100, 출력 20토큰)."""
    return JudgeResult(make_verdict(**verdict_overrides), None, 100, 20)


def paths_for(tmp_path):
    return run_paths(tmp_path, "exp-001")


def run(tmp_path, *, judge, qids, answers=None, overrides=None, budget=None, config=None, call=True,
        questions=None):
    """score_run을 짧게 부르는 도우미. 실행 폴더는 tmp_path 안에 만든다."""
    paths = paths_for(tmp_path)
    paths.dir.mkdir(parents=True, exist_ok=True)
    return score_run(
        paths=paths, questions=questions or QS, answers=answers or ANSWERS, overrides=overrides or {},
        judge=judge, config=config or CONFIG, budget=budget or Budget(1.0), qids=qids, call=call,
        now=lambda: "2026-12-18T10:00:00",
    )


def judgments(tmp_path):
    return load_judgments(paths_for(tmp_path).judgments)[0]


# --- 문항 고르기 ---

def test_select_qids_round_robin():
    # 유형을 돌아가며 하나씩: F, S, M, N, C
    assert select_qids(load_questions(V1_PATH), 5) == ["V1-F-01", "V1-S-01", "V1-M-01", "V1-N-01", "V1-C-01"]


def test_select_qids_continues_round_robin_past_one_round():
    assert select_qids(load_questions(V1_PATH), 7)[5:] == ["V1-F-02", "V1-S-02"]


def test_select_qids_none_means_all_in_order():
    qs = load_questions(V1_PATH)
    assert select_qids(qs, None) == list(qs)


def test_select_qids_limit_larger_than_set():
    assert select_qids(QS, 10) == ["T-F-01", "T-F-02"]


# --- 채점 ---

def test_scores_and_writes_one_line_per_question(tmp_path):
    report = run(tmp_path, judge=FakeJudge([ok_result(), ok_result()]), qids=["T-F-01", "T-F-02"])
    js = judgments(tmp_path)
    assert report.scored == 2 and report.called == 2
    assert js["T-F-01"].accuracy == 2 and js["T-F-01"].success
    assert js["T-F-01"].judge_model == "gpt-6.1-terra" and js["T-F-01"].judge_prompt_version == "judge-v2"
    assert js["T-F-01"].judge_reasoning_effort == "low" and js["T-F-01"].scored_at == "2026-12-18T10:00:00"
    # 비용: (100 × $1 + 20 × $5) / 1,000,000
    assert js["T-F-01"].judge_cost_usd == pytest.approx(0.0002)
    assert report.spent_usd == pytest.approx(0.0004)


def test_failed_answer_is_scored_as_failure(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result(matched_key_facts=[], must_not_hit=True)]), qids=["T-F-01"])
    j = judgments(tmp_path)["T-F-01"]
    assert j.status == "scored" and j.accuracy == 0 and j.success is False


def test_resume_does_not_call_again(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    judge = FakeJudge([])
    report = run(tmp_path, judge=judge, qids=["T-F-01"])
    assert judge.prompts == [] and report.skipped == 1


def test_unscored_question_is_called_again_on_resume(tmp_path):
    run(tmp_path, judge=FakeJudge([JudgeCallError("InternalServerError")]), qids=["T-F-01"])
    report = run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    assert report.scored == 1 and judgments(tmp_path)["T-F-01"].status == "scored"


# --- 답변이 바뀌면 다시 채점 (PR #17 리뷰 2번) ---

def test_judgment_saves_answer_fingerprint(tmp_path):
    # 채점 결과에 "어떤 답변을 채점했는지"를 지문(해시 16자리)으로 남긴다. 답변 글 자체는 남기지 않는다
    run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    sha = judgments(tmp_path)["T-F-01"].answer_sha
    assert sha == answer_fingerprint(ANSWERS["T-F-01"]) and len(sha) == 16
    assert "8개월" not in paths_for(tmp_path).judgments.read_text(encoding="utf-8")


def test_fingerprint_changes_with_answer_or_contexts_only():
    base = make_answer()
    assert answer_fingerprint(base) == answer_fingerprint(make_answer())
    assert answer_fingerprint(base) != answer_fingerprint(make_answer(answer="사업 기간은 6개월입니다."))
    assert answer_fingerprint(base) != answer_fingerprint(
        make_answer(contexts=(Context("D001#0002", "D001", "다른 근거"),)))
    # 응답 시간·토큰 수는 채점과 상관없으므로 지문에 넣지 않는다
    assert answer_fingerprint(base) == answer_fingerprint(make_answer(latency_sec=9.9, output_tokens=99))


def test_changed_answer_is_scored_again(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    new_answers = {**ANSWERS, "T-F-01": make_answer(answer="사업 기간은 6개월입니다.")}
    judge = FakeJudge([ok_result(matched_key_facts=[])])
    report = run(tmp_path, judge=judge, qids=["T-F-01"], answers=new_answers)
    assert len(judge.prompts) == 1 and report.scored == 1 and report.skipped == 0
    j = judgments(tmp_path)["T-F-01"]  # 마지막 줄(새 답변의 채점 결과)이 쓰인다
    assert j.accuracy == 0 and j.answer_sha == answer_fingerprint(new_answers["T-F-01"])


def test_changed_contexts_is_scored_again(tmp_path):
    # 답변 글이 같아도 근거가 바뀌면 충실성 판단이 달라질 수 있으므로 다시 채점한다
    run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    new_answers = {**ANSWERS, "T-F-01": make_answer(contexts=(Context("D001#0002", "D001", "다른 근거"),))}
    judge = FakeJudge([ok_result()])
    run(tmp_path, judge=judge, qids=["T-F-01"], answers=new_answers)
    assert len(judge.prompts) == 1


def test_old_judgment_without_fingerprint_is_scored_again(tmp_path):
    # 지문이 없는 옛 결과(이 기능 전에 만든 judgments.jsonl)도 읽을 수 있고, 같은 답변인지 모르므로 다시 채점한다
    run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    path = paths_for(tmp_path).judgments
    record = json.loads(path.read_text(encoding="utf-8"))
    del record["answer_sha"]
    path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    assert judgments(tmp_path)["T-F-01"].answer_sha is None
    judge = FakeJudge([ok_result()])
    run(tmp_path, judge=judge, qids=["T-F-01"])
    assert len(judge.prompts) == 1


def test_override_is_kept_when_answer_changes(tmp_path):
    # 사람이 고친 값은 overrides.jsonl이 정하므로, 답변이 바뀌어도 채점 모델을 부르지 않는다
    overrides = {"T-F-01": make_verdict()}
    run(tmp_path, judge=FakeJudge([]), overrides=overrides, qids=["T-F-01"])
    judge = FakeJudge([])
    new_answers = {**ANSWERS, "T-F-01": make_answer(answer="바뀐 답변")}
    run(tmp_path, judge=judge, overrides=overrides, qids=["T-F-01"], answers=new_answers)
    assert judge.prompts == [] and judgments(tmp_path)["T-F-01"].overridden


def test_calls_needed_and_changed_include_changed_answer(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result(), ok_result()]), qids=["T-F-01", "T-F-02"])
    new_answers = {**ANSWERS, "T-F-02": make_answer(qid="T-F-02", answer="바뀐 답변")}
    existing = judgments(tmp_path)
    assert calls_needed(list(QS), QS, new_answers, existing, {}) == ["T-F-02"]
    assert changed_since_scoring(list(QS), QS, new_answers, existing, {}) == ["T-F-02"]
    # 처음 채점하는 문항은 "바뀐 문항"이 아니다
    assert changed_since_scoring(list(QS), QS, ANSWERS, {}, {}) == []


def test_changed_includes_removed_override(tmp_path):
    # overrides.jsonl에서 줄을 지운 문항: 남아 있는 사람 판정은 더 이상 지금 입력과 맞지 않는다 (PR #17 3차 리뷰 1번)
    run(tmp_path, judge=FakeJudge([]), overrides={"T-F-01": make_verdict()}, qids=["T-F-01"])
    assert changed_since_scoring(list(QS), QS, ANSWERS, judgments(tmp_path), {}) == ["T-F-01"]


def test_changed_includes_regenerated_answer(tmp_path):
    # 생성 실패였다가 답변을 다시 만든 문항: 남아 있는 "생성 실패" 판정은 지금 답변과 맞지 않는다 (PR #17 3차 리뷰 1번)
    failed = {**ANSWERS, "T-F-01": make_answer(answer=None, contexts=(), error="timeout")}
    run(tmp_path, judge=FakeJudge([]), qids=["T-F-01"], answers=failed)
    assert changed_since_scoring(list(QS), QS, ANSWERS, judgments(tmp_path), {}) == ["T-F-01"]


def test_changed_excludes_current_override_and_unscored(tmp_path):
    # 사람 값이 그대로 있는 문항과 아직 채점하지 못한 문항은 "바뀐 문항"이 아니다
    overrides = {"T-F-01": make_verdict()}
    run(tmp_path, judge=FakeJudge([]), overrides=overrides, qids=["T-F-01"])
    run(tmp_path, judge=FakeJudge([JudgeCallError("서버 오류"), JudgeCallError("서버 오류")]), qids=["T-F-02"])
    assert judgments(tmp_path)["T-F-02"].status == "unscored"
    assert changed_since_scoring(list(QS), QS, ANSWERS, judgments(tmp_path), overrides) == []


# --- 정답셋(문항)이 바뀌면 다시 채점 (PR #17 2차 리뷰 2번) ---

# key_facts를 1개 → 3개로 늘린 T-F-01 (동욱 님 재현과 같은 상황)
CHANGED_QS = {**QS, "T-F-01": make_question(qid="T-F-01", key_facts=("사업 기간 8개월", "착수일", "종료일"))}


def test_judgment_saves_question_fingerprint(tmp_path):
    # 어떤 채점 기준(문항)으로 채점했는지 지문을 남긴다. 문항 글 자체는 남기지 않는다
    run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    sha = judgments(tmp_path)["T-F-01"].question_sha
    assert sha == question_fingerprint(QS["T-F-01"]) and len(sha) == 16
    assert "사업 기간은?" not in paths_for(tmp_path).judgments.read_text(encoding="utf-8")


@pytest.mark.parametrize("change", [
    dict(key_facts=("사업 기간 8개월", "착수일")),
    dict(min_key_facts=1),
    dict(required_key_facts=["사업 기간 8개월"]),
    dict(must_not=["6개월이라고 답함"]),
    dict(reference_answer="계약일로부터 6개월입니다."),
    dict(question="사업 기간은 몇 개월인가요?"),
])
def test_question_fingerprint_changes_with_any_scoring_field(change):
    assert question_fingerprint(make_question()) == question_fingerprint(make_question())
    assert question_fingerprint(make_question()) != question_fingerprint(make_question(**change))


@pytest.mark.parametrize("change", [
    dict(review_note="메모 수정"),  # 질문셋 JSON에만 있고 Question에 담지 않는 칸
    dict(answerable="partial"),
    dict(evidence=[{"doc_id": "R001", "quote": "고친 근거"}]),
    dict(absence_check={"near_miss_evidence": []}),
    # 에이전트 질문셋의 칸. 에이전트 실행과 agent_summary.json에만 쓴다
    dict(scenario="R"),
    dict(as_of_date="2024-05-10"),
    dict(expected_tools=["notices", "clients"]),
])
def test_question_fingerprint_ignores_fields_not_used_for_scoring(change):
    # 채점 프롬프트와 점수 계산에 쓰지 않는 칸은 바꿔도 다시 채점하지 않는다(돈이 들고 비교 묶음이 갈리므로).
    # evidence·absence_check는 정답 근거 방식(gold)의 contexts가 되는데, 그 변화는 답변 지문(answer_sha)이 잡는다
    assert question_fingerprint(make_question()) == question_fingerprint(make_question(**change))


def test_every_question_field_is_sorted_into_scoring_or_not():
    # Question에 칸이 새로 생기면 채점에 쓰는지 정해서 둘 중 한 곳에 넣어야 이 테스트가 통과한다
    from dataclasses import fields

    from evaluation.generation.runner import NOT_SCORING_FIELDS, SCORING_FIELDS
    names = {f.name for f in fields(make_question())}
    assert set(SCORING_FIELDS) | set(NOT_SCORING_FIELDS) == names
    assert not set(SCORING_FIELDS) & set(NOT_SCORING_FIELDS)


def test_changed_question_is_scored_again(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result(matched_key_facts=[1])]), qids=["T-F-01"])
    judge = FakeJudge([ok_result(matched_key_facts=[1])])
    report = run(tmp_path, judge=judge, qids=["T-F-01"], questions=CHANGED_QS)
    assert len(judge.prompts) == 1 and report.scored == 1 and report.skipped == 0
    j = judgments(tmp_path)["T-F-01"]
    # 3개 중 1개만 맞혔으므로 이제 2점이 아니다(옛 기준이면 1개 중 1개 = 2점)
    assert j.accuracy != 2 and j.question_sha == question_fingerprint(CHANGED_QS["T-F-01"])


def test_old_judgment_without_question_fingerprint_is_scored_again(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    path = paths_for(tmp_path).judgments
    record = json.loads(path.read_text(encoding="utf-8"))
    del record["question_sha"]
    path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
    assert judgments(tmp_path)["T-F-01"].question_sha is None
    judge = FakeJudge([ok_result()])
    run(tmp_path, judge=judge, qids=["T-F-01"])
    assert len(judge.prompts) == 1


def test_override_is_rewritten_when_question_changes(tmp_path):
    # 사람이 고친 값은 그대로 쓰지만, 점수는 바뀐 기준(key_facts 3개)으로 다시 계산해서 새로 적는다
    overrides = {"T-F-01": make_verdict(matched_key_facts=[1])}
    run(tmp_path, judge=FakeJudge([]), overrides=overrides, qids=["T-F-01"])
    assert judgments(tmp_path)["T-F-01"].accuracy == 2
    run(tmp_path, judge=FakeJudge([]), overrides=overrides, qids=["T-F-01"], questions=CHANGED_QS)
    j = judgments(tmp_path)["T-F-01"]
    assert j.overridden and j.accuracy != 2 and j.question_sha == question_fingerprint(CHANGED_QS["T-F-01"])


def test_generation_error_is_rewritten_when_question_changes(tmp_path):
    failed = {**ANSWERS, "T-F-01": make_answer(answer=None, error="timeout")}
    run(tmp_path, judge=FakeJudge([]), qids=["T-F-01"], answers=failed)
    run(tmp_path, judge=FakeJudge([]), qids=["T-F-01"], answers=failed, questions=CHANGED_QS)
    assert judgments(tmp_path)["T-F-01"].question_sha == question_fingerprint(CHANGED_QS["T-F-01"])


def test_calls_needed_and_changed_include_changed_question(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result(), ok_result()]), qids=["T-F-01", "T-F-02"])
    existing = judgments(tmp_path)
    assert calls_needed(list(QS), CHANGED_QS, ANSWERS, existing, {}) == ["T-F-01"]
    assert changed_since_scoring(list(QS), CHANGED_QS, ANSWERS, existing, {}) == ["T-F-01"]


def test_generation_error_is_failure_without_call(tmp_path):
    judge = FakeJudge([])
    report = run(tmp_path, judge=judge, answers={"T-F-01": make_answer(answer=None, error="timeout")}, qids=["T-F-01"])
    j = judgments(tmp_path)["T-F-01"]
    assert judge.prompts == [] and j.status == "generation_error" and j.success is False and j.accuracy == 0
    assert report.generation_errors == 1


def test_generation_error_for_no_answer_has_no_accuracy(tmp_path):
    qs_no = {"T-N-01": make_question(qid="T-N-01", expected_behavior="no_answer", answerable="no")}
    paths = paths_for(tmp_path)
    paths.dir.mkdir(parents=True)
    score_run(paths=paths, questions=qs_no, answers={"T-N-01": make_answer(qid="T-N-01", answer=None, error="x")},
              overrides={}, judge=FakeJudge([]), config=CONFIG, budget=Budget(1.0), qids=["T-N-01"])
    j = load_judgments(paths.judgments)[0]["T-N-01"]
    assert j.accuracy is None and j.success is False


def test_generation_error_not_written_twice(tmp_path):
    answers = {"T-F-01": make_answer(answer=None, error="timeout")}
    run(tmp_path, judge=FakeJudge([]), answers=answers, qids=["T-F-01"])
    run(tmp_path, judge=FakeJudge([]), answers=answers, qids=["T-F-01"])
    assert len(paths_for(tmp_path).judgments.read_text(encoding="utf-8").splitlines()) == 1


def test_bad_format_retries_once_then_unscored(tmp_path):
    bad = JudgeResult(None, "parse", 10, 5)
    judge = FakeJudge([bad, bad])
    report = run(tmp_path, judge=judge, qids=["T-F-01"])
    j = judgments(tmp_path)["T-F-01"]
    assert len(judge.prompts) == 2 and j.status == "unscored" and j.unscored_reason == "채점 모델 응답 형식 오류"
    # 토큰과 비용은 두 번의 호출을 합친 값
    assert j.judge_input_tokens == 20 and j.judge_output_tokens == 10 and report.called == 2


def test_invalid_verdict_counts_as_bad_format(tmp_path):
    judge = FakeJudge([ok_result(matched_key_facts=[9]), ok_result()])
    run(tmp_path, judge=judge, qids=["T-F-01"])
    j = judgments(tmp_path)["T-F-01"]
    assert len(judge.prompts) == 2 and j.status == "scored" and j.judge_input_tokens == 200


def test_saved_verdict_is_the_cleaned_one(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result(matched_key_facts=[1, 1])]), qids=["T-F-01"])
    assert judgments(tmp_path)["T-F-01"].verdict.matched_key_facts == [1]


# --- 상한, 오류 ---

def test_budget_stops_before_exceeding(tmp_path):
    report = run(tmp_path, judge=FakeJudge([ok_result()] * 3), budget=Budget(0.0), qids=["T-F-01"])
    assert report.stopped_by_budget and report.called == 0


def test_budget_checked_before_retry(tmp_path):
    # 첫 호출 뒤 남은 돈이 다음 호출의 최대 비용보다 적으면 다시 부르지 않고 멈춘다
    one_call_max = estimate_run(["T-F-01"], QS, ANSWERS, CONFIG).max_total_usd
    # 첫 호출이 $0.006(입력 1000 × $1 + 출력 1000 × $5)을 써서, 남은 돈으로는 두 번째 호출의 최대 비용이 안 된다
    judge = FakeJudge([JudgeResult(None, "parse", 1000, 1000), ok_result()])
    report = run(tmp_path, judge=judge, budget=Budget(one_call_max * 1.5), qids=["T-F-01"])
    assert report.stopped_by_budget and len(judge.prompts) == 1


def test_fatal_error_stops_run(tmp_path):
    judge = FakeJudge([JudgeFatalError("AuthenticationError"), ok_result()])
    report = run(tmp_path, judge=judge, qids=["T-F-01", "T-F-02"])
    assert report.fatal_error and len(judge.prompts) == 1 and not paths_for(tmp_path).judgments.exists()


def test_call_error_marks_unscored_and_continues(tmp_path):
    report = run(tmp_path, judge=FakeJudge([JudgeCallError("InternalServerError"), ok_result()]),
                 qids=["T-F-01", "T-F-02"])
    assert report.unscored == 1 and report.scored == 1
    assert judgments(tmp_path)["T-F-01"].unscored_reason == "API 오류: InternalServerError"


def test_too_long_input_not_sent(tmp_path):
    judge = FakeJudge([])
    run(tmp_path, judge=judge, config=replace(CONFIG, max_input_tokens=10), qids=["T-F-01"])
    assert judge.prompts == [] and judgments(tmp_path)["T-F-01"].unscored_reason == "입력이 너무 김"


def test_no_call_mode_does_not_call(tmp_path):
    judge = FakeJudge([])
    report = run(tmp_path, judge=judge, qids=["T-F-01"], call=False)
    assert judge.prompts == [] and report.called == 0 and not paths_for(tmp_path).judgments.exists()


# --- 사람이 고친 값 ---

def test_override_replaces_judge(tmp_path):
    judge = FakeJudge([])
    report = run(tmp_path, judge=judge, overrides={"T-F-01": make_verdict()}, qids=["T-F-01"])
    j = judgments(tmp_path)["T-F-01"]
    assert judge.prompts == [] and j.overridden and j.status == "scored" and j.judge_cost_usd == 0
    assert report.overridden == 1


def test_override_replaces_existing_judge_result(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    run(tmp_path, judge=FakeJudge([]), overrides={"T-F-01": make_verdict(matched_key_facts=[])}, qids=["T-F-01"])
    j = judgments(tmp_path)["T-F-01"]
    assert j.overridden and j.accuracy == 0


def test_same_override_not_written_twice(tmp_path):
    overrides = {"T-F-01": make_verdict()}
    run(tmp_path, judge=FakeJudge([]), overrides=overrides, qids=["T-F-01"])
    run(tmp_path, judge=FakeJudge([]), overrides=overrides, qids=["T-F-01"])
    assert len(paths_for(tmp_path).judgments.read_text(encoding="utf-8").splitlines()) == 1


def test_invalid_override_stops_with_input_error(tmp_path):
    with pytest.raises(EvalInputError, match="overrides.jsonl의 T-F-01"):
        run(tmp_path, judge=FakeJudge([]), overrides={"T-F-01": make_verdict(matched_key_facts=[5])}, qids=["T-F-01"])


def test_check_overrides_rejects_bad_value_before_any_call():
    # 채점을 시작하기 전에 모든 사람 값을 검사한다 (PR #17 3차 리뷰 2번)
    with pytest.raises(EvalInputError, match="overrides.jsonl의 T-F-02"):
        check_overrides(QS, {"T-F-01": make_verdict(), "T-F-02": make_verdict(matched_key_facts=[5])})


def test_check_overrides_returns_cleaned_values():
    # 검사를 통과한 값은 validate_verdict가 정리한 값으로 돌려준다(번호 중복 제거 등)
    checked = check_overrides(QS, {"T-F-01": make_verdict(matched_key_facts=[1, 1])})
    assert checked["T-F-01"].matched_key_facts == [1]


def test_removed_override_is_judged_again(tmp_path):
    # overrides.jsonl에서 줄을 지우면 그 문항은 다시 채점 모델이 채점한다
    run(tmp_path, judge=FakeJudge([]), overrides={"T-F-01": make_verdict()}, qids=["T-F-01"])
    judge = FakeJudge([ok_result()])
    run(tmp_path, judge=judge, qids=["T-F-01"])
    assert len(judge.prompts) == 1 and not judgments(tmp_path)["T-F-01"].overridden


# --- 기존 결과 확인, 호출할 문항, 예상 비용 ---

def test_version_mismatch_detected(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    existing = judgments(tmp_path)
    check_existing(existing, CONFIG)  # 같은 설정이면 통과
    with pytest.raises(VersionMismatchError, match="채점 모델 설정"):
        check_existing(existing, replace(CONFIG, reasoning_effort="high"))


def test_version_mismatch_ignores_overrides(tmp_path):
    run(tmp_path, judge=FakeJudge([]), overrides={"T-F-01": make_verdict()}, qids=["T-F-01"])
    check_existing(judgments(tmp_path), replace(CONFIG, judge_model="gpt-6-luna"))


def test_calls_needed_skips_override_error_and_scored(tmp_path):
    run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    qs3 = {**QS, "T-F-03": make_question(qid="T-F-03"), "T-F-04": make_question(qid="T-F-04")}
    answers = {**ANSWERS, "T-F-03": make_answer(qid="T-F-03", answer=None, error="x"),
               "T-F-04": make_answer(qid="T-F-04")}
    needed = calls_needed(list(qs3), qs3, answers, judgments(tmp_path), {"T-F-02": make_verdict()})
    assert needed == ["T-F-04"]


def test_estimate_counts_only_needed_calls():
    est = estimate_run(["T-F-01"], QS, ANSWERS, CONFIG)
    assert est.count == 1 and est.avg_input_tokens > 0
    # 출력은 최대치(1000토큰 × $5)로 가정하므로 적어도 $0.005
    assert est.max_total_usd >= 0.005


def test_estimate_skips_generation_errors_and_too_long():
    answers = {"T-F-01": make_answer(answer=None, error="x"), "T-F-02": make_answer(qid="T-F-02")}
    assert estimate_run(["T-F-01", "T-F-02"], QS, answers, CONFIG).count == 1
    assert estimate_run(["T-F-02"], QS, ANSWERS, replace(CONFIG, max_input_tokens=10)).count == 0


def test_estimate_needs_judge_price():
    with pytest.raises(EvalInputError, match="채점 모델 단가"):
        estimate_run(["T-F-01"], QS, ANSWERS, replace(CONFIG, prices={}))


# --- 검토 3(Task 10 뒤)에서 찾은 문제: 중간에 멈춰도 쓴 돈은 기록한다 ---

def test_budget_stop_after_paid_attempt_records_cost(tmp_path):
    # 첫 시도(형식 오류)에 돈을 쓰고 두 번째 시도 전에 상한에 걸리면, 쓴 돈을 "채점 못 함"으로 남긴다
    one_call_max = estimate_run(["T-F-01"], QS, ANSWERS, CONFIG).max_total_usd
    judge = FakeJudge([JudgeResult(None, "parse", 1000, 1000)])
    report = run(tmp_path, judge=judge, budget=Budget(one_call_max * 1.5), qids=["T-F-01", "T-F-02"])
    j = judgments(tmp_path)["T-F-01"]
    assert report.stopped_by_budget and report.unscored == 1
    assert j.status == "unscored" and j.unscored_reason == "비용 상한으로 멈춤"
    assert j.judge_cost_usd == pytest.approx(0.006) and j.judge_output_tokens == 1000
    assert "T-F-02" not in judgments(tmp_path)


def test_fatal_after_paid_attempt_records_cost(tmp_path):
    judge = FakeJudge([JudgeResult(None, "parse", 1000, 1000), JudgeFatalError("AuthenticationError")])
    report = run(tmp_path, judge=judge, qids=["T-F-01", "T-F-02"])
    j = judgments(tmp_path)["T-F-01"]
    assert report.fatal_error and j.status == "unscored" and j.unscored_reason == "전체 중지 오류"
    assert j.judge_cost_usd == pytest.approx(0.006)


def test_stopped_question_is_retried_next_run(tmp_path):
    one_call_max = estimate_run(["T-F-01"], QS, ANSWERS, CONFIG).max_total_usd
    run(tmp_path, judge=FakeJudge([JudgeResult(None, "parse", 1000, 1000)]),
        budget=Budget(one_call_max * 1.5), qids=["T-F-01"])
    report = run(tmp_path, judge=FakeJudge([ok_result()]), qids=["T-F-01"])
    assert report.scored == 1 and judgments(tmp_path)["T-F-01"].status == "scored"
