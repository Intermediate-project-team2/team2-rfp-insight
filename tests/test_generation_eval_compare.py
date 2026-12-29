"""실행 비교와 V1 판정 테스트. summary.json은 지어낸 숫자로 만든다."""

import json

import pytest

from evaluation.generation.compare import (
    format_report,
    group_key,
    judge_group,
    load_summaries,
    total_judge_cost,
)
from evaluation.generation.schema import CATEGORY_ORDER, EvalInputError

# 테스트에서 쓰는 유형 약자 → 유형 이름
LETTERS = dict(zip("FSMNC", CATEGORY_ORDER))


def summ(run_id, created_at, ready=True, context_mode="retrieved", judge_cost=0.0, effort="none",
         changed="바꾼 것", question_set_sha="aaaa1111bbbb2222", **success):
    """summary.json 모양의 지어낸 자료. 성공 수를 주지 않은 유형은 10."""
    return {
        "run_id": run_id, "created_at": created_at, "changed": changed, "question_set": "V1",
        "question_set_sha": question_set_sha,
        "context_mode": context_mode, "run_info": {},
        "judge": {"model": "gpt-6.1-terra", "reasoning_effort": effort, "temperature": None,
                  "prompt_version": "judge-v1"},
        "metrics": {"accuracy_pct": 80.0, "faithfulness_pct": 90.0, "correct_refusal_pct": 75.0,
                    "wrong_refusal_pct": 2.4, "context_kept_pct": None},
        "success_by_category": {name: {"success": success.get(letter, 10), "total": 10, "unscored": 0}
                                for letter, name in LETTERS.items()},
        "cost_usd": {"generation": None, "judge": judge_cost},
        "v1_ready": ready,
    }


# --- 판정 규칙 ---

def test_first_ready_run_is_baseline():
    rows = judge_group([summ("a", "2026-12-19", F=9)], margin=1)
    assert rows[0].verdict == "기준"
    assert rows[0].success["simple_fact"] == 9 and rows[0].failed_categories == ()


def test_pass_within_margin_fail_beyond():
    rows = judge_group([summ("a", "2026-12-19", F=9, C=7), summ("b", "2026-12-20", F=8, C=7),
                        summ("c", "2026-12-21", F=9, C=5)], margin=1)
    assert [r.verdict for r in rows] == ["기준", "통과", "실패"]
    assert rows[2].failed_categories == ("follow_up",)


def test_best_is_highest_so_far_not_baseline():
    # b가 F=10으로 최고 기록을 올렸으므로 c의 F=8은 10 − 1 = 9에 못 미친다
    rows = judge_group([summ("a", "2026-12-19", F=8), summ("b", "2026-12-20", F=10),
                        summ("c", "2026-12-21", F=8)], margin=1)
    assert [r.verdict for r in rows] == ["기준", "통과", "실패"]
    assert rows[2].failed_categories == ("simple_fact",)


def test_failed_run_does_not_update_best():
    # 최고 기록은 "기준"과 "통과"한 실행에서만 올린다(PR #17 2차 리뷰).
    # b는 F에서 실패했으므로 b의 C=10은 최고 기록이 되지 않는다. c는 a의 기록(C=7) 기준으로 C=8 → 통과
    rows = judge_group([summ("a", "2026-12-19", C=7), summ("b", "2026-12-20", F=5, C=10),
                        summ("c", "2026-12-21", C=8)], margin=1)
    assert [r.verdict for r in rows] == ["기준", "실패", "통과"]


def test_failed_run_low_score_does_not_lower_the_bar():
    # 실패한 실행의 낮은 점수도 기준에 영향을 주지 않는다: c는 여전히 a의 F=10과 비교된다
    rows = judge_group([summ("a", "2026-12-19", F=10), summ("b", "2026-12-20", F=5),
                        summ("c", "2026-12-21", F=8)], margin=1)
    assert [r.verdict for r in rows] == ["기준", "실패", "실패"]
    assert rows[2].failed_categories == ("simple_fact",)


def test_report_explains_best_comes_from_passing_runs():
    report = format_report([summ("a", "2026-12-19")], margin=1)
    assert "최고 기록은 기준과 통과한 실행에서만" in report


def test_margin_zero():
    rows = judge_group([summ("a", "2026-12-19", F=9), summ("b", "2026-12-20", F=8)], margin=0)
    assert rows[1].verdict == "실패"


def test_pending_run_does_not_set_best():
    rows = judge_group([summ("a", "2026-12-19", F=10, ready=False), summ("b", "2026-12-20", F=7)], margin=1)
    assert [r.verdict for r in rows] == ["보류", "기준"]


def test_sorted_by_created_at():
    rows = judge_group([summ("late", "2026-12-21", F=5), summ("early", "2026-12-19", F=9)], margin=1)
    assert [r.run_id for r in rows] == ["early", "late"]
    assert [r.verdict for r in rows] == ["기준", "실패"]


def test_failed_categories_in_category_order():
    rows = judge_group([summ("a", "2026-12-19"), summ("b", "2026-12-20", C=1, F=1)], margin=1)
    assert rows[1].failed_categories == ("simple_fact", "follow_up")


def test_row_carries_metrics_and_cost():
    row = judge_group([summ("a", "2026-12-19", judge_cost=0.12, changed="top-k 5")], margin=1)[0]
    assert row.metrics["accuracy_pct"] == 80.0 and row.judge_cost_usd == 0.12 and row.changed == "top-k 5"


# --- 묶음 ---

def test_groups_do_not_mix():
    a = summ("a", "2026-12-19", context_mode="gold")
    b = summ("b", "2026-12-20", context_mode="retrieved")
    assert group_key(a) != group_key(b)
    report = format_report([a, b], margin=1)
    assert report.count("| 기준 |") == 2  # 표의 판정 칸만 센다(위 설명 문장에도 "기준"이 있으므로)


def test_changed_question_set_is_a_separate_group():
    # 정답셋을 고치기 전(a)과 후(b)의 실행은 이름이 V1로 같아도 다른 표에 나온다(점수를 비교할 수 없으므로)
    a = summ("a", "2026-12-19", question_set_sha="aaaa1111bbbb2222")
    b = summ("b", "2026-12-20", F=5, question_set_sha="cccc3333dddd4444")
    assert group_key(a) != group_key(b)
    report = format_report([a, b], margin=1)
    assert report.count("## V1") == 2
    assert "aaaa1111" in report and "cccc3333" in report
    assert report.count("| 기준 |") == 2  # b는 자기 묶음의 첫 실행이라 "기준"


def test_old_summary_without_question_set_fingerprint_still_works():
    # 이 기능 전에 만든 summary.json에도 표가 나와야 한다(Traceback 없이)
    old = summ("a", "2026-12-19")
    del old["question_set_sha"]
    assert "a" in format_report([old], margin=1)


def test_group_key_includes_reasoning_effort():
    assert group_key(summ("a", "x", effort="none")) != group_key(summ("b", "x", effort="low"))
    assert group_key(summ("a", "x")) == ("V1", "aaaa1111bbbb2222", "gpt-6.1-terra", "none", "judge-v1", "retrieved")


# --- 비용 ---

def test_total_judge_cost():
    assert total_judge_cost([summ("a", "x", judge_cost=0.4), summ("b", "y", judge_cost=0.35)]) == pytest.approx(0.75)


def test_total_judge_cost_empty():
    assert total_judge_cost([]) == 0.0


# --- 보고서 ---

def test_report_shows_runs_and_total_cost():
    report = format_report([summ("exp-001", "2026-12-19T10:00:00", judge_cost=0.4, changed="처음 실행"),
                            summ("exp-002", "2026-12-20T10:00:00", judge_cost=0.35, C=5)], margin=1)
    assert "exp-001" in report and "exp-002" in report and "처음 실행" in report
    assert "채점 모델 gpt-6.1-terra" in report and "retrieved" in report  # 묶음 조건
    assert "실패" in report and "C" in report                       # 못 미친 유형 표시
    assert report.rstrip().endswith("지금까지 채점에 쓴 돈: $0.7500")


def test_report_shows_null_metric_as_dash():
    report = format_report([summ("a", "2026-12-19")], margin=1)
    assert "None" not in report and "-" in report


def test_report_escapes_pipe_in_changed():
    report = format_report([summ("a", "2026-12-19", changed="A|B")], margin=1)
    assert "A\\|B" in report


def test_report_with_no_runs():
    report = format_report([], margin=1)
    assert "비교할 실행이 없습니다" in report and "$0.0000" in report


# --- 에이전트와 생성 베이스라인 ---

def test_agent_and_generation_are_judged_separately_in_one_table():
    generation = [summ("01-baseline", "2026-12-19", F=5), summ("02-top-k-9", "2026-12-21", F=5)]
    agent = {**summ("01-baseline", "2026-12-20", F=10), "target": "agent"}
    rows = judge_group([*generation, agent], margin=1)
    # 에이전트의 F=10이 뒤에 돌린 생성 베이스라인(F=5)을 "실패"로 만들지 않는다
    assert [(r.run_id, r.target, r.verdict) for r in rows] == [
        ("01-baseline", "generation", "기준"), ("01-baseline", "agent", "기준"), ("02-top-k-9", "generation", "통과")]
    report = format_report([*generation, agent], margin=1)
    assert report.count("## V1") == 1
    assert "| 01-baseline |" in report and "| 01-baseline (agent) |" in report


# --- 파일 읽기 ---

def test_load_summaries_marks_the_target(tmp_path):
    for target in ("generation", "agent"):
        (tmp_path / "01-baseline" / target).mkdir(parents=True)
        (tmp_path / "01-baseline" / target / "summary.json").write_text(
            json.dumps(summ("01-baseline", "2026-12-19")), encoding="utf-8")
    assert sorted(s["target"] for s in load_summaries(tmp_path)) == ["agent", "generation"]


def test_load_summaries_missing_dir(tmp_path):
    assert load_summaries(tmp_path / "없음") == []


def test_load_summaries_reads_each_run(tmp_path):
    for run_id in ("exp-002", "exp-001"):
        (tmp_path / run_id / "generation").mkdir(parents=True)
        (tmp_path / run_id / "generation" / "summary.json").write_text(
            json.dumps(summ(run_id, "2026-12-19"), ensure_ascii=False), encoding="utf-8")
    (tmp_path / "exp-003" / "generation").mkdir(parents=True)  # 아직 요약이 없는 실험은 건너뜀
    (tmp_path / "exp-004" / "retrieval").mkdir(parents=True)   # 검색 결과만 있는 실험도 건너뜀
    assert [s["run_id"] for s in load_summaries(tmp_path)] == ["exp-001", "exp-002"]


def test_load_summaries_broken_file_names_it(tmp_path):
    (tmp_path / "exp-001" / "generation").mkdir(parents=True)
    (tmp_path / "exp-001" / "generation" / "summary.json").write_text("{깨짐", encoding="utf-8")
    with pytest.raises(EvalInputError, match="exp-001"):
        load_summaries(tmp_path)
