"""생성 평가 명령. 저장소 폴더에서 실행한다.

    .venv\\Scripts\\python -m evaluation.generation estimate --run 01-baseline
    .venv\\Scripts\\python -m evaluation.generation score --run 01-baseline --limit 5
    .venv\\Scripts\\python -m evaluation.generation compare

- estimate: 예상 비용만 보여 준다. API를 부르지 않는다.
- score: 비용을 보여 주고 허락을 받은 뒤 채점한다. 끝나면 summary.json과 failures.md를 만든다.
- compare: 모든 실행의 summary.json을 비교하고 V1 판정을 보여 준다.

오류는 "오류: ..." 한 줄로 보여 주고 종료 코드 1을 돌려준다(추적 메시지 traceback은 보여 주지 않는다).
"""

import argparse
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from dotenv import dotenv_values

from src.config import PROJECT_ROOT, ConfigurationError, load_settings

from .compare import SHORT_NAMES, format_report, load_summaries
from .cost import Budget, price_warning
from .files import (
    RunPaths,
    load_answers,
    load_judgments,
    load_overrides,
    load_questions,
    load_run_info,
    question_set_path,
    run_paths,
    runs_dir,
    spent_judge_cost,
)
from .judge import Judge, JudgeSetupError, OpenAIJudge, check_tracing_off, load_api_key
from .runner import (
    VersionMismatchError,
    calls_needed,
    changed_since_scoring,
    check_existing,
    check_overrides,
    estimate_run,
    score_run,
    select_qids,
)
from .schema import Answer, EvalInputError, Judgment, Question, RunInfo, Verdict
from .settings import DEFAULT_CONFIG_PATH, JudgeConfig, load_judge_config
from .summary import summarize, write_failures, write_summary

# 테스트에서 바꿔 끼울 수 있도록 모듈 변수로 둔다
CONFIG_PATH = DEFAULT_CONFIG_PATH
ENV_FILE = PROJECT_ROOT / ".env"

JudgeFactory = Callable[[JudgeConfig], Judge]


@dataclass
class LoadedRun:
    """실행 폴더에서 읽은 것 전부."""
    paths: RunPaths
    run_info: RunInfo
    questions: dict[str, Question]
    answers: dict[str, Answer]
    overrides: dict[str, Verdict]
    existing: dict[str, Judgment]
    config: JudgeConfig


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m evaluation.generation", description="생성 평가(채점) 명령")
    commands = parser.add_subparsers(dest="command", required=True)

    estimate = commands.add_parser("estimate", help="예상 비용 보기 (API를 부르지 않음)")
    estimate.add_argument("--run", required=True, help="실험 이름 ({RFP_DATA_DIR}/runs/ 아래 폴더 이름)")
    estimate.add_argument("--limit", type=int, help="N문항만 (유형을 돌아가며 고름)")
    estimate.add_argument("--rescore", action="store_true", help="이미 채점한 문항도 다시 채점할 때의 비용")

    score = commands.add_parser("score", help="채점하기")
    score.add_argument("--run", required=True, help="실험 이름 ({RFP_DATA_DIR}/runs/ 아래 폴더 이름)")
    score.add_argument("--limit", type=int, help="N문항만 (유형을 돌아가며 고름)")
    score.add_argument("--budget", type=float, help="이번 실행의 비용 상한(달러). 기본은 설정 파일 값")
    score.add_argument("--yes", action="store_true", help="묻지 않고 바로 진행")
    score.add_argument("--rescore", action="store_true", help="기존 채점 결과를 백업하고 처음부터 다시 채점")
    score.add_argument("--no-call", action="store_true", help="채점 모델을 부르지 않고 요약만 다시 만들기")

    commands.add_parser("compare", help="실행끼리 비교하고 V1 판정 보기")
    return parser


def _use_utf8_output() -> None:
    """Windows 콘솔(cp949)에서 "−", "≥" 같은 기호 때문에 죽지 않도록 출력을 UTF-8로 바꾼다."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):  # pytest가 출력을 가로챌 때는 없을 수 있다
            stream.reconfigure(encoding="utf-8")


def _check_numbers(args: argparse.Namespace) -> None:
    if args.limit is not None and args.limit < 1:
        raise EvalInputError("--limit은 1 이상이어야 합니다")
    if getattr(args, "budget", None) is not None and args.budget <= 0:
        raise EvalInputError("--budget은 0보다 커야 합니다")


def _check_option_combinations(args: argparse.Namespace) -> None:
    """같이 쓰면 결과가 망가지는 옵션 조합을 막는다(파일을 건드리기 전에).

    --rescore는 judgments.jsonl 전체를 백업하고 비운다. 그래서
    - --limit N과 같이 쓰면 N문항만 다시 채점되고 나머지는 "채점 안 함"이 되어 compare에서 "보류"가 된다.
    - --no-call과 같이 쓰면 채점 모델을 부르지 않으니 결과를 비우기만 한다.
    """
    if not args.rescore:
        return
    if args.limit is not None:
        raise EvalInputError("--rescore는 --limit과 같이 쓸 수 없습니다. "
                             "일부만 시험하려면 새 실험 폴더에서 --limit을 쓰세요.")
    if getattr(args, "no_call", False):
        raise EvalInputError("--rescore는 --no-call과 같이 쓸 수 없습니다(채점 결과를 비우기만 합니다).")


def _load_run(run_id: str) -> LoadedRun:
    """실행 폴더의 파일과 설정을 모두 읽는다. 읽다가 생긴 경고는 화면에 보여 준다."""
    data_dir = load_settings().data_dir
    # 이름 규칙(영어 소문자, 숫자, 하이픈)을 검사하므로 "../다른폴더" 같은 이름도 막힌다
    try:
        paths = run_paths(data_dir, run_id)
    except ValueError as e:
        raise EvalInputError(str(e)) from None
    if not paths.dir.is_dir():
        raise EvalInputError(f"실행 폴더가 없습니다: runs/{run_id}/generation")
    run_info = load_run_info(paths.run_info)
    questions = load_questions(question_set_path(data_dir, run_info.question_set))
    cohort = paths.dir / "chunking_cohort.json"
    if cohort.exists():
        from src.chunking.experiment import digest, read
        subset = read(cohort)
        ids = subset["qids"]
        if (not ids or len(set(ids)) != len(ids) or not set(ids) <= questions.keys()
                or ids != run_info.raw["question_data"]["qids"]
                or digest(question_set_path(data_dir, run_info.question_set))
                != subset["hashes"]["v1_questions_50.json"]):
            raise EvalInputError("청킹 실험 문항 또는 질문셋 불일치")
        questions = {qid: questions[qid] for qid in ids}
    answers, answer_warnings = load_answers(paths.answers, questions)
    # 사람이 고친 값은 여기서 모두 검사한다. 예상 비용을 보여 주거나 채점 모델을 부르기 전에 멈추려는 것이다
    overrides = check_overrides(questions, load_overrides(paths.overrides, questions))
    config = load_judge_config(CONFIG_PATH)
    existing, judgment_warnings = load_judgments(paths.judgments)
    for warning in [*answer_warnings, *judgment_warnings]:
        print(f"주의: {warning}")
    return LoadedRun(paths, run_info, questions, answers, overrides, existing, config)


def _estimate_line(run: LoadedRun, qids: list[str]) -> str:
    estimate = estimate_run(qids, run.questions, run.answers, run.config)
    return (f"문항 {estimate.count}개 · 문항당 평균 입력 약 {estimate.avg_input_tokens}토큰 · "
            f"최대 예상 비용 ${estimate.max_total_usd:.3f}{price_warning(run.config)}")


def _changed_line(changed: list[str]) -> str:
    """답변·채점 기준·overrides.jsonl이 바뀌어 다시 채점하는 문항 안내. 예상 비용이 왜 늘었는지 알 수 있게 보여 준다."""
    return (f"답변·채점 기준(질문셋)·overrides.jsonl이 바뀐 문항 {len(changed)}개는 다시 채점합니다"
            f"(이전 채점 때와 답변·근거·문항이 다르거나, 사람이 고친 줄을 지웠거나, 확인할 수 없는 옛 결과): "
            + ", ".join(changed))


def _cmd_estimate(args: argparse.Namespace) -> int:
    run = _load_run(args.run)
    existing = {} if args.rescore else run.existing
    if not args.rescore:
        check_existing(existing, run.config)
    qids = select_qids(run.questions, args.limit)
    needed = calls_needed(qids, run.questions, run.answers, existing, run.overrides)
    changed = changed_since_scoring(qids, run.questions, run.answers, existing, run.overrides)
    if changed:
        print(_changed_line(changed))
    print(_estimate_line(run, needed))
    if not needed:
        print("채점 모델을 부를 문항이 없습니다. (이미 채점한 문항, 생성 실패, 사람이 고친 문항은 빼고 셉니다)")
    return 0


def _default_judge_factory(environ: Mapping[str, str]) -> JudgeFactory:
    """진짜 채점 모델을 만드는 함수를 돌려준다. 키와 외부 기록 설정은 지금 미리 확인한다."""
    check_tracing_off(environ, dotenv_values(ENV_FILE))
    api_key = load_api_key(ENV_FILE, environ)
    return lambda config: OpenAIJudge(config, api_key)


def _cmd_score(args: argparse.Namespace, judge_factory: JudgeFactory | None,
               input_fn: Callable[[str], str], environ: Mapping[str, str]) -> int:
    run = _load_run(args.run)
    config, paths = run.config, run.paths

    # 1. 기존 결과 확인: --rescore면 처음부터(기존 결과는 없는 셈 치고 비용을 센다),
    #    아니면 채점 모델 설정이 같은지 확인
    if args.rescore:
        run.existing = {}
    else:
        check_existing(run.existing, config)

    # 2. 채점 모델을 불러야 하는 문항이 있으면 예상 비용을 보여 주고 허락을 받는다
    qids = select_qids(run.questions, args.limit)
    needed = [] if args.no_call else calls_needed(qids, run.questions, run.answers, run.existing, run.overrides)
    changed = changed_since_scoring(qids, run.questions, run.answers, run.existing, run.overrides)
    if changed and args.no_call:
        # --no-call은 채점 모델을 부르지 않으므로 바뀐 문항도 다시 채점하지 않는다. 그 사실을 알린다.
        # 바뀐 문항의 옛 판정은 요약에 쓰지 않고 "아직 채점 안 함"으로 센다(V1 판정 보류)
        print(f"경고: 답변·채점 기준(질문셋)·overrides.jsonl이 바뀐 문항 {len(changed)}개가 있지만 --no-call이라 "
              f"다시 채점하지 않습니다. 이 문항들은 요약에서 '아직 채점 안 함'으로 세고 V1 판정은 보류됩니다. "
              f"정확한 요약이 필요하면 --no-call 없이 다시 실행하세요.", file=sys.stderr)
    judge = None
    if needed:
        if changed:
            print(_changed_line(changed))
        print(_estimate_line(run, needed))
        # 키와 외부 기록 설정은 묻기 전에 확인한다(허락한 뒤에 키가 없다고 멈추지 않게)
        factory = judge_factory if judge_factory is not None else _default_judge_factory(environ)
        if not args.yes and input_fn("진행할까요? (y/N) ").strip().lower() not in ("y", "yes"):
            print("취소했습니다.")
            return 1
        judge = factory(config)

    # --rescore면 이제 기존 채점 결과를 백업 파일로 옮긴다.
    # 키 확인과 "진행할까요?" 허락이 끝난 뒤에 옮겨야 한다. 먼저 옮기면, 취소하거나 키가 없어
    # 멈췄을 때 결과가 이미 사라져 다음 score가 모든 문항을 처음부터 다시 채점한다(돈이 또 나감).
    # score_run이 시작할 때 judgments.jsonl을 읽으므로 score_run보다는 앞이어야 한다.
    if args.rescore and paths.judgments.exists():
        backup = paths.dir / f"judgments.{datetime.now():%Y%m%d-%H%M%S}.bak.jsonl"
        paths.judgments.rename(backup)
        print(f"기존 채점 결과를 {backup.name}(으)로 옮기고 처음부터 채점합니다.")

    # 3. 채점. 문항마다 judgments.jsonl에 바로 저장된다
    budget = Budget(args.budget if args.budget is not None else config.default_budget_usd)
    report = score_run(paths=paths, questions=run.questions, answers=run.answers, overrides=run.overrides,
                       judge=judge, config=config, budget=budget, qids=qids, call=bool(needed))

    # 4. 중간에 멈췄더라도 지금까지의 결과로 요약을 만든다
    judgments, _ = load_judgments(paths.judgments)
    # 채점 비용은 다시 채점한 줄과 백업 파일까지 모두 더한다(실제로 나간 돈)
    summary = summarize(run.run_info, run.questions, run.answers, judgments, config,
                        judge_cost_usd=spent_judge_cost(paths), overrides=run.overrides)
    write_summary(paths.summary, summary)
    write_failures(paths.failures, run.questions, run.answers, judgments, run.overrides)

    # 5. 결과 보여 주기
    print(f"채점 {report.scored} · 건너뜀 {report.skipped} · 채점 못 함 {report.unscored} · "
          f"생성 실패 {report.generation_errors} · 사람 수정 {report.overridden}")
    print(f"이번 채점 비용: ${report.spent_usd:.3f}{price_warning(config)}")
    if report.stopped_by_budget:
        print(f"비용 상한 ${budget.limit_usd}에 닿아 멈췄습니다. 다시 실행하면 이어서 채점합니다.")
    print("유형별 성공: " + " · ".join(
        f"{SHORT_NAMES.get(category, category)} {c['success']}/{c['total']}"
        for category, c in summary["success_by_category"].items()))
    print(f"요약: {paths.summary}")
    if report.fatal_error:
        print(f"오류: {report.fatal_error}", file=sys.stderr)
        return 1
    return 0


def _cmd_compare() -> int:
    config = load_judge_config(CONFIG_PATH)
    summaries = load_summaries(runs_dir(load_settings().data_dir))
    print(format_report(summaries, config.v1_pass_margin), end="")
    return 0


def main(argv: list[str] | None = None, *, judge_factory: JudgeFactory | None = None,
         input_fn: Callable[[str], str] = input, environ: Mapping[str, str] | None = None) -> int:
    """명령을 실행하고 종료 코드를 돌려준다. 0 성공, 1 오류, 2 명령 형식 오류."""
    _use_utf8_output()
    try:
        args = _build_parser().parse_args(argv)
    except SystemExit as e:  # argparse는 형식 오류면 2, --help면 0으로 끝내려 한다
        return e.code if isinstance(e.code, int) else 2
    try:
        if args.command != "compare":
            _check_numbers(args)
            _check_option_combinations(args)
        if args.command == "estimate":
            return _cmd_estimate(args)
        if args.command == "score":
            return _cmd_score(args, judge_factory, input_fn, os.environ if environ is None else environ)
        return _cmd_compare()
    except (EvalInputError, JudgeSetupError, VersionMismatchError, ConfigurationError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("중단했습니다. 채점한 문항은 저장되어 있어 다시 실행하면 이어서 채점합니다.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
