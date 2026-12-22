"""명령(estimate, score, compare) 테스트. 자료는 모두 지어낸 값이고, 실제 API를 부르지 않는다."""

import json
import os
import shutil
import socket
import subprocess
import sys

import pytest

from evaluation.generation import __main__ as cli
from evaluation.generation.__main__ import main
from evaluation.generation.cost import count_tokens
from evaluation.generation.judge import TRACING_VARIABLES, JudgeFatalError, JudgeResult
from generation_eval_helpers import REPO_ROOT, FakeJudge, make_verdict

# 지어낸 질문셋 2문항 (질문셋 JSON과 같은 모양)
QUESTIONS = [
    {"qid": "V1-F-01", "category": "simple_fact", "history": [], "question": "사업 기간은?",
     "answerable": "yes", "expected_behavior": "answer", "reference_answer": "8개월입니다.",
     "key_facts": ["사업 기간 8개월"], "must_not": [], "min_key_facts": None, "required_key_facts": [],
     "scoring_note": "", "evidence": [], "absence_check": None},
    {"qid": "V1-S-01", "category": "single_document", "history": [], "question": "발주 기관은?",
     "answerable": "yes", "expected_behavior": "answer", "reference_answer": "가나다 공사입니다.",
     "key_facts": ["가나다 공사"], "must_not": [], "min_key_facts": None, "required_key_facts": [],
     "scoring_note": "", "evidence": [], "absence_check": None},
]
CONFIG = {
    "judge_model": "gpt-6.1-terra", "reasoning_effort": "low", "temperature": None,
    "max_output_tokens": 1000, "max_input_tokens": 100000, "default_budget_usd": 1.0, "v1_pass_margin": 1,
    "prices_per_1m_tokens": {"gpt-6.1-terra": {"input": 1.0, "output": 5.0},
                             "gpt-6-luna": {"input": None, "output": None}},
    "prices_checked_at": None, "prices_source": "테스트",
}


def ok_result():
    return JudgeResult(make_verdict(matched_key_facts=[1]), None, 100, 20)


@pytest.fixture(autouse=True)
def safe_environment(tmp_path, monkeypatch):
    """모든 테스트에 적용: 데이터 폴더는 tmp_path, 설정은 테스트용, 진짜 .env는 읽지 않고, 인터넷은 막는다."""
    monkeypatch.setenv("RFP_DATA_DIR", str(tmp_path))
    for name in ("OPENAI_API_KEY", *TRACING_VARIABLES):
        monkeypatch.delenv(name, raising=False)
    config_path = tmp_path / "generation_judge.json"
    config_path.write_text(json.dumps(CONFIG), encoding="utf-8")
    monkeypatch.setattr(cli, "CONFIG_PATH", config_path)
    monkeypatch.setattr(cli, "ENV_FILE", tmp_path / "없는.env")

    # 인터넷을 막기 전에 tiktoken 인코딩을 미리 불러 둔다.
    # tiktoken은 처음 쓸 때 인코딩 파일을 내려받는데(OpenAI API 호출 아님), 캐시가 빈 컴퓨터
    # (예: GitHub CI)에서는 아래에서 인터넷을 막은 뒤라 내려받지 못해 estimate·score 테스트가 실패한다.
    # 한 번 불러오면 메모리에 남으므로(lru_cache) 그 뒤로는 인터넷이 필요 없다.
    count_tokens("")

    def blocked(*args, **kwargs):
        raise AssertionError("테스트에서 인터넷 연결을 시도했습니다")
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)


@pytest.fixture
def run_dir(tmp_path):
    """질문셋 2문항, 답변 2줄, run_info.json이 있는 실행 폴더 exp-001."""
    qs_dir = tmp_path / "evaluation" / "v1"
    qs_dir.mkdir(parents=True)
    (qs_dir / "v1_questions_50.json").write_text(json.dumps(QUESTIONS, ensure_ascii=False), encoding="utf-8")
    folder = tmp_path / "runs" / "exp-001" / "generation"
    folder.mkdir(parents=True)
    answers = [{"qid": q["qid"], "answer": "지어낸 답변입니다.", "error": None, "model": "gpt-6-luna",
                "contexts": [{"chunk_id": "D#1", "doc_id": "D", "text": "지어낸 근거"}],
                "latency_sec": 1.5, "input_tokens": 300, "output_tokens": 40} for q in QUESTIONS]
    (folder / "answers.jsonl").write_text(
        "".join(json.dumps(a, ensure_ascii=False) + "\n" for a in answers), encoding="utf-8")
    (folder / "run_info.json").write_text(json.dumps(
        {"run_id": "exp-001", "created_at": "2026-12-18T10:00:00", "question_set": "V1",
         "context_mode": "retrieved", "changed": "처음 실행"}, ensure_ascii=False), encoding="utf-8")
    return folder


def fake_factory(responses):
    """judge_factory 대용. 만들어진 가짜 채점 모델을 made에 모아 둔다."""
    made = []

    def factory(config):
        judge = FakeJudge(responses)
        made.append(judge)
        return judge
    factory.made = made
    return factory


# --- Review Focus 4: 없는 실행 이름 ---

def test_cli_missing_run_folder(run_dir, capsys):
    assert main(["score", "--run", "exp-999", "--yes"], judge_factory=lambda c: FakeJudge([])) == 1
    err = capsys.readouterr().err
    assert "실행 폴더가 없습니다" in err and "Traceback" not in err


def test_cli_estimate_missing_run_folder(run_dir, capsys):
    assert main(["estimate", "--run", "exp-999"]) == 1
    assert "실행 폴더가 없습니다" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["../exp-001", "Exp-001", "exp_001", ""])
def test_cli_rejects_run_name_outside_rule(run_dir, capsys, name):
    # 실험 이름 규칙(영어 소문자, 숫자, 하이픈)에 맞지 않으면 runs/ 밖을 가리키기 전에 멈춘다
    assert main(["estimate", "--run", name]) == 1
    err = capsys.readouterr().err
    assert "실험 이름" in err and "Traceback" not in err


# --- estimate ---

def test_cli_estimate_makes_no_calls(run_dir, capsys):
    factory_called = []
    assert main(["estimate", "--run", "exp-001"], judge_factory=lambda c: factory_called.append(1)) == 0
    out = capsys.readouterr().out
    assert factory_called == [] and "최대 예상 비용" in out and "문항 2개" in out


def test_cli_estimate_limit(run_dir, capsys):
    assert main(["estimate", "--run", "exp-001", "--limit", "1"]) == 0
    assert "문항 1개" in capsys.readouterr().out


def test_cli_estimate_warns_unchecked_price(run_dir, capsys):
    assert main(["estimate", "--run", "exp-001"]) == 0
    assert "단가 미확인" in capsys.readouterr().out  # prices_checked_at이 null


def test_cli_estimate_after_all_scored_says_nothing_to_call(run_dir, capsys):
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    capsys.readouterr()  # 채점할 때 나온 글은 버린다
    assert main(["estimate", "--run", "exp-001"]) == 0
    assert "채점 모델을 부를 문항이 없습니다" in capsys.readouterr().out


# --- 채점 대상 (--target) ---

def test_cli_target_agent_scores_only_the_agent_folder(run_dir, capsys):
    agent_dir = run_dir.parent / "agent"
    shutil.copytree(run_dir, agent_dir)
    factory = fake_factory([ok_result()] * 2)
    assert main(["score", "--run", "exp-001", "--target", "agent", "--yes"], judge_factory=factory) == 0
    assert (agent_dir / "summary.json").exists() and not (run_dir / "summary.json").exists()
    capsys.readouterr()
    assert main(["compare"]) == 0
    assert "| exp-001 (agent) |" in capsys.readouterr().out


def test_cli_target_agent_missing_folder(run_dir, capsys):
    assert main(["estimate", "--run", "exp-001", "--target", "agent"]) == 1
    assert "runs/exp-001/agent" in capsys.readouterr().err


def test_cli_rejects_unknown_target(run_dir):
    assert main(["estimate", "--run", "exp-001", "--target", "retrieval"]) == 2


# --- score ---

def test_cli_score_writes_summary(run_dir, capsys):
    factory = fake_factory([ok_result()] * 2)
    assert main(["score", "--run", "exp-001", "--yes"], judge_factory=factory) == 0
    assert (run_dir / "summary.json").exists() and (run_dir / "failures.md").exists()
    assert len(factory.made[0].prompts) == 2
    out = capsys.readouterr().out
    assert "채점 2" in out and "summary.json" in out
    assert json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))["counts"]["scored"] == 2


def test_cli_score_cancel(run_dir, capsys):
    assert main(["score", "--run", "exp-001"], judge_factory=lambda c: FakeJudge([]), input_fn=lambda _: "n") == 1
    assert not (run_dir / "judgments.jsonl").exists()
    assert "취소했습니다" in capsys.readouterr().out


def test_cli_score_asks_before_calling(run_dir, capsys):
    asked = []
    factory = fake_factory([ok_result()] * 2)
    assert main(["score", "--run", "exp-001"], judge_factory=factory,
                input_fn=lambda text: asked.append(text) or "y") == 0
    assert asked == ["진행할까요? (y/N) "]
    assert "최대 예상 비용" in capsys.readouterr().out


def test_cli_score_second_run_skips_without_asking(run_dir, capsys):
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    asked = []
    factory = fake_factory([])
    assert main(["score", "--run", "exp-001"], judge_factory=factory, input_fn=lambda t: asked.append(t) or "n") == 0
    assert asked == [] and factory.made == []  # 채점할 문항이 없으면 묻지도, 채점 모델을 만들지도 않는다
    assert "건너뜀 2" in capsys.readouterr().out


def test_cli_score_limit(run_dir):
    factory = fake_factory([ok_result()])
    assert main(["score", "--run", "exp-001", "--yes", "--limit", "1"], judge_factory=factory) == 0
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["counts"]["scored"] == 1 and summary["counts"]["not_scored_yet"] == 1


def test_cli_score_budget_stop_message(run_dir, capsys):
    # 상한이 아주 작으면 한 문항도 못 보내고 멈춘다
    assert main(["score", "--run", "exp-001", "--yes", "--budget", "0.000001"],
                judge_factory=fake_factory([])) == 0
    out = capsys.readouterr().out
    assert "비용 상한" in out and "이어서 채점" in out
    assert (run_dir / "summary.json").exists()


def test_cli_score_fatal_error_writes_summary_then_fails(run_dir, capsys):
    factory = fake_factory([ok_result(), JudgeFatalError("API 키가 잘못되었습니다")])
    assert main(["score", "--run", "exp-001", "--yes"], judge_factory=factory) == 1
    assert (run_dir / "summary.json").exists()
    assert "오류: API 키가 잘못되었습니다" in capsys.readouterr().err


def test_cli_rejects_bad_numbers(run_dir, capsys):
    assert main(["score", "--run", "exp-001", "--yes", "--budget", "0"], judge_factory=fake_factory([])) == 1
    assert main(["score", "--run", "exp-001", "--yes", "--limit", "0"], judge_factory=fake_factory([])) == 1
    assert not (run_dir / "judgments.jsonl").exists()


def test_cli_version_mismatch(run_dir, monkeypatch, capsys):
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    changed = {**CONFIG, "reasoning_effort": "medium"}
    cli.CONFIG_PATH.write_text(json.dumps(changed), encoding="utf-8")
    assert main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([])) == 1
    assert "--rescore" in capsys.readouterr().err


def test_cli_no_call_rebuilds_summary_without_key(run_dir):
    # judgments.jsonl을 미리 써 둔 상태. judge_factory를 주지 않고 environ={}여도 키 없이 성공해야 함
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    (run_dir / "summary.json").unlink()
    assert main(["score", "--run", "exp-001", "--no-call"], environ={}) == 0
    assert (run_dir / "summary.json").exists()


def test_cli_resumes_after_last_line_cut_in_korean(run_dir, capsys):
    # 동욱 님 재현(PR #17 3차 리뷰 3번): 마지막 줄이 한글 중간에서 끊기면 "UTF-8이 아닙니다"로 멈춰 이어서 채점할 수 없었다
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    path = run_dir / "judgments.jsonl"
    lines = path.read_bytes().splitlines(keepends=True)
    last = json.loads(lines[-1])
    last["verdict"]["reason"] = "금액이 다릅니다."
    data = json.dumps(last, ensure_ascii=False).encode("utf-8")
    path.write_bytes(b"".join(lines[:-1]) + data[:data.index("금".encode("utf-8")) + 1])
    capsys.readouterr()
    assert main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()])) == 0
    captured = capsys.readouterr()
    # 경고는 다른 "주의:" 안내처럼 화면(stdout)에 나온다
    assert "마지막 줄(2번째)" in captured.out and "UTF-8" not in captured.out + captured.err
    assert "채점 1 · 건너뜀 1" in captured.out


def test_cli_missing_key(run_dir, capsys):
    assert main(["score", "--run", "exp-001", "--yes"], environ={}) == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().err


def test_cli_refuses_tracing(run_dir, capsys):
    assert main(["score", "--run", "exp-001", "--yes"], environ={"LANGSMITH_TRACING": "true", "OPENAI_API_KEY": "k"}) == 1
    assert "LANGSMITH_TRACING" in capsys.readouterr().err


def test_cli_rescore_keeps_backup(run_dir):
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    factory = fake_factory([ok_result()] * 2)
    assert main(["score", "--run", "exp-001", "--yes", "--rescore"], judge_factory=factory) == 0
    assert list(run_dir.glob("judgments.*.bak.jsonl"))
    assert len(factory.made[0].prompts) == 2  # 처음부터 다시 채점


def test_cli_score_rescores_changed_answers_and_says_so(run_dir, capsys):
    # 같은 실험 폴더의 답변을 다시 만들면, 옛 점수를 쓰지 않고 바뀐 문항만 다시 채점하며 화면에 알려 준다
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    path = run_dir / "answers.jsonl"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    lines[0]["answer"] = "새로 만든 답변입니다."
    path.write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in lines), encoding="utf-8")
    capsys.readouterr()
    factory = fake_factory([ok_result()])
    assert main(["score", "--run", "exp-001", "--yes"], judge_factory=factory) == 0
    out = capsys.readouterr().out
    assert len(factory.made[0].prompts) == 1
    assert "overrides.jsonl이 바뀐 문항 1개" in out and "채점 1 · 건너뜀 1" in out
    # estimate도 같은 안내를 보여 준다(돈이 드는 문항 수가 왜 늘었는지 알 수 있게)
    lines[1]["answer"] = "이것도 새 답변입니다."
    path.write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in lines), encoding="utf-8")
    assert main(["estimate", "--run", "exp-001"]) == 0
    assert "overrides.jsonl이 바뀐 문항 1개" in capsys.readouterr().out


def test_cli_score_rescores_after_question_set_changes(run_dir, capsys):
    # 동욱 님 재현: key_facts 1개로 채점 → 질문셋에서 3개로 바꾸고 다시 score → 전에는 "채점 0 · 건너뜀 1", 정확성 100%
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    qs_path = run_dir.parents[2] / "evaluation" / "v1" / "v1_questions_50.json"
    questions = json.loads(qs_path.read_text(encoding="utf-8"))
    questions[0]["key_facts"] = ["사업 기간 8개월", "착수일", "종료일"]
    qs_path.write_text(json.dumps(questions, ensure_ascii=False), encoding="utf-8")
    capsys.readouterr()
    factory = fake_factory([ok_result()])  # 1번만 맞혔다고 답하는 채점 모델
    assert main(["score", "--run", "exp-001", "--yes"], judge_factory=factory) == 0
    out = capsys.readouterr().out
    assert len(factory.made[0].prompts) == 1
    assert "채점 기준(질문셋)·overrides.jsonl이 바뀐 문항" in out and "채점 1 · 건너뜀 1" in out
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["metrics"]["accuracy_pct"] != 100.0


def test_cli_no_call_warns_about_changed_answers(run_dir, capsys):
    # --no-call은 채점 모델을 부르지 않으므로, 답변이 바뀌었으면 경고하고 그 문항의 옛 점수는 요약에 쓰지 않는다
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    path = run_dir / "answers.jsonl"
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    lines[0]["answer"] = "새로 만든 답변입니다."
    path.write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in lines), encoding="utf-8")
    capsys.readouterr()
    assert main(["score", "--run", "exp-001", "--no-call"], environ={}) == 0
    assert "overrides.jsonl이 바뀐 문항 1개" in capsys.readouterr().err
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["counts"]["not_scored_yet"] == 1 and summary["v1_ready"] is False


def test_cli_no_call_does_not_use_removed_override(run_dir, capsys):
    # 동욱 님 재현(PR #17 3차 리뷰 1번): overrides.jsonl에서 줄을 지우고 --no-call로 요약하면
    # 지운 사람 판정이 경고 없이 요약에 들어갔다. 이제 경고하고, 그 문항은 "아직 채점 안 함"으로 센다
    override = {"qid": "V1-F-01", "refused": False, "must_not_hit": False, "matched_key_facts": [1],
                "faithful": True, "context_kept": None}
    (run_dir / "overrides.jsonl").write_text(json.dumps(override) + "\n", encoding="utf-8")
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()]))
    (run_dir / "overrides.jsonl").write_text("", encoding="utf-8")
    capsys.readouterr()
    assert main(["score", "--run", "exp-001", "--no-call"], environ={}) == 0
    assert "바뀐 문항 1개" in capsys.readouterr().err
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["counts"]["overridden"] == 0 and summary["counts"]["not_scored_yet"] == 1
    assert summary["v1_ready"] is False


@pytest.mark.parametrize("argv", [
    ["score", "--run", "exp-001", "--yes", "--rescore", "--limit", "1"],
    ["score", "--run", "exp-001", "--yes", "--rescore", "--no-call"],
    ["estimate", "--run", "exp-001", "--rescore", "--limit", "1"],
])
def test_cli_rescore_rejects_limit_and_no_call(run_dir, capsys, argv):
    # PR #17 리뷰: --rescore는 파일 전체를 백업하므로
    # --limit과 같이 쓰면 나머지 문항이 "채점 안 함"이 되고, --no-call과 같이 쓰면 결과를 비우기만 한다
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    before = (run_dir / "judgments.jsonl").read_text(encoding="utf-8")
    capsys.readouterr()
    assert main(argv, judge_factory=fake_factory([])) == 1
    err = capsys.readouterr().err
    assert "--rescore" in err and "Traceback" not in err
    assert (run_dir / "judgments.jsonl").read_text(encoding="utf-8") == before
    assert not list(run_dir.glob("judgments.*.bak.jsonl"))


def test_cli_rescore_cancel_keeps_judgments(run_dir, capsys):
    # --rescore에서 "진행할까요?"에 n이라고 하면, 기존 채점 결과를 옮기지 않아야 한다
    # (옮겨 버리면 다음 score가 모든 문항을 처음부터 다시 채점해 돈이 또 나간다)
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    before = (run_dir / "judgments.jsonl").read_text(encoding="utf-8")
    assert main(["score", "--run", "exp-001", "--rescore"], judge_factory=fake_factory([]),
                input_fn=lambda _: "n") == 1
    assert "취소했습니다" in capsys.readouterr().out
    assert (run_dir / "judgments.jsonl").read_text(encoding="utf-8") == before
    assert not list(run_dir.glob("judgments.*.bak.jsonl"))


def test_cli_rescore_missing_key_keeps_judgments(run_dir, capsys):
    # 키가 없어 멈출 때도 마찬가지로 기존 채점 결과를 옮기지 않아야 한다
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    before = (run_dir / "judgments.jsonl").read_text(encoding="utf-8")
    assert main(["score", "--run", "exp-001", "--yes", "--rescore"], environ={}) == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().err
    assert (run_dir / "judgments.jsonl").read_text(encoding="utf-8") == before
    assert not list(run_dir.glob("judgments.*.bak.jsonl"))


def test_cli_prints_load_warnings(run_dir, capsys):
    # 답변 파일에서 한 문항이 빠지면 경고를 보여 주고 그 문항은 생성 실패로 센다
    lines = (run_dir / "answers.jsonl").read_text(encoding="utf-8").splitlines()
    (run_dir / "answers.jsonl").write_text(lines[0] + "\n", encoding="utf-8")
    assert main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()])) == 0
    out = capsys.readouterr().out
    assert "주의: 답변이 없는 문항 1개" in out and "생성 실패 1" in out
    # 답변이 빠진 실행은 V1 판정을 보류한다(동욱 님 재현: 2문항 중 1문항만 있는 answers → v1_ready: True였음)
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["counts"]["missing_answer"] == 1 and summary["v1_ready"] is False
    assert main(["compare"]) == 0
    assert "보류" in capsys.readouterr().out


@pytest.mark.parametrize("command", [["score", "--run", "exp-001", "--yes"], ["estimate", "--run", "exp-001"]])
def test_cli_bad_override_stops_before_any_call(run_dir, capsys, command):
    # 동욱 님 재현(PR #17 3차 리뷰 2번): 두 번째 문항의 override 번호가 범위를 벗어나면,
    # 첫 번째 문항을 채점 모델에 보내 돈을 쓴 뒤에야 멈췄다. 이제 예상 비용을 보여 주기 전에 멈춘다
    override = {"qid": "V1-S-01", "refused": False, "must_not_hit": False, "matched_key_facts": [5],
                "faithful": True, "context_kept": None}
    (run_dir / "overrides.jsonl").write_text(json.dumps(override) + "\n", encoding="utf-8")
    factory = fake_factory([ok_result()])
    assert main(command, judge_factory=factory) == 1
    captured = capsys.readouterr()
    assert factory.made == [] and "최대 예상 비용" not in captured.out
    assert "overrides.jsonl의 V1-S-01" in captured.err and "Traceback" not in captured.err
    assert not (run_dir / "judgments.jsonl").exists()


def test_cli_bad_input_file_is_one_line(run_dir, capsys):
    (run_dir / "run_info.json").write_text("{깨짐", encoding="utf-8")
    assert main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([])) == 1
    err = capsys.readouterr().err
    assert err.startswith("오류: ") and "Traceback" not in err


# --- compare ---

def test_cli_compare_empty(capsys):
    assert main(["compare"]) == 0
    assert "비교할 실행이 없습니다" in capsys.readouterr().out


def test_cli_compare_after_score(run_dir, capsys):
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()] * 2))
    capsys.readouterr()
    assert main(["compare"]) == 0
    out = capsys.readouterr().out
    assert "exp-001" in out and "기준" in out


# --- 명령 형식 ---

def test_cli_unknown_command_returns_2(capsys):
    assert main(["없는명령"]) == 2


# --- Review Focus 5: cp949 콘솔 ---

def test_cli_prints_korean_on_cp949_console(tmp_path):
    # cp949는 한글은 출력할 수 있지만 "−", "≥" 같은 기호는 못 한다. main이 UTF-8로 바꿔 두는지 본다
    env = {**os.environ, "PYTHONIOENCODING": "cp949", "RFP_DATA_DIR": str(tmp_path)}
    code = "from evaluation.generation.__main__ import main; rc = main(['compare']); print('최고 기록 − 1 ≥'); raise SystemExit(rc)"
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, env=env, capture_output=True)
    assert r.returncode == 0
    assert "최고 기록 − 1 ≥" in r.stdout.decode("utf-8")


# --- 검토 3(Task 10 뒤)에서 찾은 문제: 다시 채점해도 앞에서 쓴 돈이 요약에 남는다 ---

def test_cli_summary_counts_retried_and_rescored_cost(run_dir):
    bad = JudgeResult(None, "parse", 100, 1000)  # 형식 오류도 돈은 나간다: $0.0051
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([bad, bad, ok_result()]))
    main(["score", "--run", "exp-001", "--yes"], judge_factory=fake_factory([ok_result()]))
    main(["score", "--run", "exp-001", "--yes", "--rescore"], judge_factory=fake_factory([ok_result()] * 2))
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    # 첫 실행 2 × 0.0051 + 0.0002, 둘째 0.0002, 다시 채점 2 × 0.0002
    assert summary["cost_usd"]["judge"] == pytest.approx(0.0102 + 0.0002 * 4)
