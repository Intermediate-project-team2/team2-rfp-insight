"""채점 실행 흐름: 채점할 문항 고르기, 예상 비용, 문항마다 채점 모델을 불러 결과를 바로 저장하기.

문항 하나를 끝낼 때마다 judgments.jsonl에 한 줄을 쓴다.
그래서 중간에 멈춰도 이미 채점한 문항은 남고, 다시 실행하면 남은 문항만 채점한다(돈을 두 번 내지 않음).
"""

import hashlib
import json
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime

from .cost import Budget, call_cost_usd, estimate_input_tokens
from .files import RunPaths, append_jsonl, load_judgments
from .judge import Judge, JudgeCallError, JudgeFatalError, JudgeResult
from .prompts import JUDGE_PROMPT_VERSION, build_judge_prompt
from .schema import CATEGORY_ORDER, Answer, EvalInputError, Judgment, Question, Verdict
from .scoring import InvalidVerdict, accuracy_score, is_success, validate_verdict
from .settings import JudgeConfig

# 채점 모델 응답이 형식에 안 맞을 때 몇 번까지 부르는지 (처음 1번 + 다시 1번)
MAX_ATTEMPTS = 2


# --- 문항 고르기 ---

def select_qids(questions: dict[str, Question], limit: int | None) -> list[str]:
    """채점할 문항을 고른다.

    limit이 None이면 전부(질문셋 순서). 숫자면 유형을 돌아가며 하나씩 고른다.
    예: V1에서 5 → V1-F-01, V1-S-01, V1-M-01, V1-N-01, V1-C-01 (유형마다 1개씩 시험해 볼 때)
    """
    if limit is None:
        return list(questions)
    # 유형별 줄: {"simple_fact": [F-01, F-02, ...], ...}. CATEGORY_ORDER 순서로 만들어 둔다
    queues: dict[str, list[str]] = {category: [] for category in CATEGORY_ORDER}
    for q in questions.values():
        # setdefault: CATEGORY_ORDER에 없는 유형이면 맨 뒤에 새 줄을 만든다
        queues.setdefault(q.category, []).append(q.qid)
    chosen: list[str] = []
    while len(chosen) < limit and any(queues.values()):
        for queue in queues.values():
            if queue and len(chosen) < limit:
                chosen.append(queue.pop(0))
    return chosen


# --- 기존 결과 확인 ---

class VersionMismatchError(RuntimeError):
    """기존 채점 결과가 지금과 다른 채점 모델 설정으로 만들어짐. 섞으면 비교할 수 없다."""


def check_existing(existing: dict[str, Judgment], config: JudgeConfig) -> None:
    """채점 모델이 채점한 기존 결과의 모델·프롬프트 버전·추론 단계가 지금과 같은지 확인한다."""
    current = (config.judge_model, JUDGE_PROMPT_VERSION, config.reasoning_effort)
    for j in existing.values():
        # 사람이 고친 결과는 채점 모델 설정과 상관없으므로 보지 않는다
        if j.status == "scored" and not j.overridden:
            if (j.judge_model, j.judge_prompt_version, j.judge_reasoning_effort) != current:
                raise VersionMismatchError("기존 채점 결과의 채점 모델 설정이 다릅니다. --rescore로 다시 채점하세요.")


def answer_fingerprint(answer: Answer) -> str:
    """답변의 지문. 답변 글과 근거(contexts)가 같으면 같은 값, 하나라도 다르면 다른 값이 나온다.

    채점 결과에 이 값을 함께 저장해 두고, 다음 실행에서 지금 답변의 지문과 비교한다.
    응답 시간·토큰 수는 채점에 쓰지 않으므로 넣지 않는다(다시 생성하면 늘 달라지기 때문).
    sha256 해시의 앞 16자리만 쓴다. 해시는 원래 글로 되돌릴 수 없으므로 RFP 글이 남지 않는다.
    """
    payload = json.dumps(
        {"answer": answer.answer, "contexts": [asdict(c) for c in answer.contexts]},
        ensure_ascii=False, sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


# 채점에 쓰는 문항의 칸. 채점 프롬프트(prompts.py)나 점수 계산(scoring.py), 유형별 집계(summary.py)에 들어간다.
# 이 칸이 바뀌면 옛 점수는 옛 기준으로 매긴 것이므로 다시 채점한다.
SCORING_FIELDS = (
    "qid", "category", "history", "question", "expected_behavior", "reference_answer",
    "key_facts", "must_not", "min_key_facts", "required_key_facts", "scoring_note",
)
# 채점에 쓰지 않는 칸. 바꿔도 다시 채점하지 않는다(돈이 들고, compare의 비교 묶음도 갈리므로).
# evidence·absence_check는 정답 근거 방식(gold)의 contexts를 만드는 재료인데,
# 그 contexts가 바뀌면 답변 지문(answer_sha)이 달라져서 그쪽에서 다시 채점된다.
# scenario, as_of_date, expected_tools는 에이전트 실행과 요약(evaluation/agent/agent_metrics.py)에만 쓴다.
NOT_SCORING_FIELDS = ("answerable", "evidence", "absence_check", "scenario", "as_of_date", "expected_tools")


def question_fingerprint(question: Question) -> str:
    """문항(채점 기준)의 지문. SCORING_FIELDS의 칸이 하나라도 바뀌면 다른 값이 나온다.

    채점 결과에 이 값을 함께 저장해 두고, 다음 실행에서 지금 질문셋의 지문과 비교한다.
    정답셋을 고치면(예: key_facts를 1개 → 3개) 옛 점수는 옛 기준으로 매긴 것이고,
    matched_key_facts의 번호도 다른 항목을 가리킬 수 있으므로 다시 채점해야 한다.
    """
    values = asdict(question)
    payload = json.dumps({name: values[name] for name in SCORING_FIELDS}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def _same_inputs(existing: Judgment, question: Question, answer: Answer) -> bool:
    """기존 결과가 지금과 같은 답변·같은 문항으로 만들어졌는지. 지문이 없는 옛 결과(None)는 알 수 없으므로 False."""
    return (existing.answer_sha == answer_fingerprint(answer)
            and existing.question_sha == question_fingerprint(question))


def _already_scored(existing: Judgment | None, overrides: dict[str, Verdict], question: Question,
                    answer: Answer) -> bool:
    """채점 모델을 다시 부를 필요가 없는 기존 결과인지.

    - 사람이 고친 결과: overrides.jsonl에 그 줄이 남아 있으면 그대로 쓴다.
      그 줄이 지워졌다면 다시 채점 모델이 채점하게 한다.
    - 채점 모델의 결과: 그때 채점한 답변·문항과 지금 답변·문항의 지문이 둘 다 같을 때만 그대로 쓴다.
      지문이 없는 옛 결과(None)는 같은지 알 수 없으므로 다시 채점한다.
    """
    if existing is None or existing.status != "scored":
        return False
    if existing.overridden:
        return existing.qid in overrides
    return _same_inputs(existing, question, answer)


def check_overrides(questions: dict[str, Question], overrides: dict[str, Verdict]) -> dict[str, Verdict]:
    """사람이 고친 값(overrides.jsonl)을 모두 검사하고, 정리한 값을 돌려준다.

    채점 모델을 부르기 전(예상 비용을 보여 주기 전)에 부른다. 채점 도중에 검사하면 앞 문항들을 채점 모델에 보내
    돈을 쓴 뒤에야 멈추고, summary.json도 갱신되지 않는다. 잘못된 입력은 돈을 쓰기 전에 멈춘다.
    """
    checked = {}
    for qid, verdict in overrides.items():
        try:
            checked[qid] = validate_verdict(questions[qid], verdict)
        except InvalidVerdict as error:
            # 사람이 고쳐야 하므로 실행을 멈춘다
            raise EvalInputError(f"overrides.jsonl의 {qid}: {error}") from None
    return checked


def calls_needed(qids: list[str], questions: dict[str, Question], answers: dict[str, Answer],
                 existing: dict[str, Judgment], overrides: dict[str, Verdict]) -> list[str]:
    """실제로 채점 모델을 불러야 하는 문항. 사람이 고친 문항, 생성 실패 문항, 이미 채점한 문항은 뺀다.

    이미 채점했더라도 답변이나 문항(채점 기준)이 바뀌었으면 다시 불러야 하는 문항에 넣는다.
    """
    return [
        qid for qid in qids
        if qid not in overrides
        and answers[qid].error is None
        and not _already_scored(existing.get(qid), overrides, questions[qid], answers[qid])
    ]


def is_current(judgment: Judgment, question: Question, answer: Answer, overrides: dict[str, Verdict]) -> bool:
    """이 판정이 지금 입력(문항, 답변, overrides.jsonl)과 맞는지. 요약과 "바뀐 문항" 경고가 같은 기준을 쓴다.

    --no-call이나 비용 상한으로 다시 채점하지 못하면 옛 판정이 judgments.jsonl에 남는다.
    맞지 않는 판정을 요약에 쓰면 오류 없이 틀린 숫자(v1_ready, compare)가 나오므로 빼야 한다.
    - 문항(채점 기준)이 바뀌었으면 어떤 판정이든 옛 기준의 점수다.
    - 사람이 고친 판정: overrides.jsonl에 그 줄이 남아 있을 때만 맞다(지웠으면 채점 모델이 다시 채점해야 함).
    - overrides.jsonl에 줄이 있는데 아직 사람 값이 반영되지 않은 판정은 맞지 않다.
    - 생성 실패 판정: 지금 답변도 생성 실패일 때만 맞다(답변을 다시 만들었으면 채점해야 함).
    - 채점 모델의 판정: 그때 채점한 답변과 지금 답변의 지문이 같을 때만 맞다.
    - 채점 못 함(unscored)은 점수에 쓰지 않으므로 그대로 둔다.
    """
    if judgment.question_sha != question_fingerprint(question):
        return False
    if judgment.overridden:
        return judgment.qid in overrides
    if judgment.qid in overrides:
        return False
    if judgment.status == "generation_error":
        return answer.error is not None
    if judgment.status == "scored":
        return answer.error is None and judgment.answer_sha == answer_fingerprint(answer)
    return True


def changed_since_scoring(qids: list[str], questions: dict[str, Question], answers: dict[str, Answer],
                          existing: dict[str, Judgment], overrides: dict[str, Verdict]) -> list[str]:
    """판정은 있지만 그 뒤로 답변·문항(채점 기준)·overrides.jsonl이 바뀌어 다시 채점해야 하는 문항.

    화면에 "바뀐 문항 N개"라고 알려 주는 데 쓴다(왜 돈이 드는 문항이 늘었는지, --no-call이면 왜 요약이 보류되는지).
    지금 사람 값을 쓰는 문항과 생성 실패 답변은 채점 모델을 부르지 않으므로 넣지 않는다.
    채점 못 한 문항(unscored)도 "바뀐" 것이 아니라 아직 채점하지 못한 것이므로 넣지 않는다.
    """
    changed = []
    for qid in qids:
        old = existing.get(qid)
        if (qid not in overrides and answers[qid].error is None and old is not None
                and old.status != "unscored"
                and not is_current(old, questions[qid], answers[qid], overrides)):
            changed.append(qid)
    return changed


# --- 예상 비용 ---

@dataclass(frozen=True)
class Estimate:
    """보내기 전 예상. 출력은 최대치로 가정하므로 비용도 최대치다."""

    count: int             # 채점 모델을 부를 문항 수
    avg_input_tokens: int  # 문항당 평균 입력 토큰
    max_total_usd: float   # 전체 최대 예상 비용


def estimate_run(qids: list[str], questions: dict[str, Question], answers: dict[str, Answer],
                 config: JudgeConfig) -> Estimate:
    """프롬프트를 실제로 만들어 토큰을 세고, 최대 비용을 더한다. API는 부르지 않는다.

    생성 실패 문항과 입력이 너무 긴 문항은 채점 모델을 부르지 않으므로 세지 않는다.
    """
    price = config.judge_price
    if price is None:
        raise EvalInputError("설정 파일에 채점 모델 단가를 적으세요")
    token_counts = []
    for qid in qids:
        if answers[qid].error is not None:
            continue
        tokens = estimate_input_tokens(build_judge_prompt(questions[qid], answers[qid]))
        if tokens <= config.max_input_tokens:
            token_counts.append(tokens)
    total = sum(call_cost_usd(price, tokens, config.max_output_tokens) for tokens in token_counts)
    average = round(sum(token_counts) / len(token_counts)) if token_counts else 0
    return Estimate(count=len(token_counts), avg_input_tokens=average, max_total_usd=total)


# --- 채점 실행 ---

@dataclass
class ScoreReport:
    """채점 실행 1번의 결과 요약(화면에 보여 줄 숫자)."""

    called: int = 0             # 채점 모델을 부른 횟수(다시 부른 것 포함)
    scored: int = 0             # 이번에 채점 모델이 채점한 문항
    unscored: int = 0           # 이번에 채점 못 한 문항
    generation_errors: int = 0  # 생성 실패 문항
    overridden: int = 0         # 사람이 고친 값을 쓴 문항
    skipped: int = 0            # 이미 채점되어 건너뛴 문항
    stopped_by_budget: bool = False   # 상한 때문에 멈췄는지
    fatal_error: str | None = None    # 전체를 멈춘 오류(키·한도 문제)
    spent_usd: float = 0.0            # 이번 실행에서 쓴 채점 비용


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def score_run(*, paths: RunPaths, questions: dict[str, Question], answers: dict[str, Answer],
              overrides: dict[str, Verdict], judge: Judge | None, config: JudgeConfig, budget: Budget,
              qids: list[str], call: bool = True, now: Callable[[], str] = _now_iso) -> ScoreReport:
    """qids를 차례로 채점하고 문항마다 judgments.jsonl에 한 줄씩 쓴다.

    call=False면 채점 모델을 부르지 않는다(사람이 고친 값과 생성 실패만 기록).
    """
    if call and judge is None:
        raise ValueError("채점 모델을 부르려면 judge가 필요합니다")
    existing, _ = load_judgments(paths.judgments)  # 경고는 명령(__main__)에서 따로 보여 준다
    report = ScoreReport()
    start_spent = budget.spent_usd

    def base(qid: str, **values) -> Judgment:
        """이 문항의 Judgment. 공통 값을 채우고 나머지는 values로 받는다."""
        q = questions[qid]
        fields = dict(
            qid=qid, category=q.category, expected_behavior=q.expected_behavior, verdict=None,
            overridden=False, accuracy=None, success=None, unscored_reason=None,
            judge_model=config.judge_model, judge_prompt_version=JUDGE_PROMPT_VERSION,
            judge_reasoning_effort=config.reasoning_effort, judge_input_tokens=0, judge_output_tokens=0,
            judge_cost_usd=0.0, scored_at=now(),
            answer_sha=answer_fingerprint(answers[qid]),  # 어떤 답변을 채점했는지 남긴다
            question_sha=question_fingerprint(q),        # 어떤 채점 기준(문항)으로 채점했는지 남긴다
        )
        fields.update(values)
        return Judgment(**fields)

    def write(judgment: Judgment) -> None:
        append_jsonl(paths.judgments, judgment.to_dict())

    for qid in qids:
        q, answer, old = questions[qid], answers[qid], existing.get(qid)

        # 1) 사람이 고친 문항: 채점 모델 대신 사람 값을 쓴다.
        #    명령(__main__)은 시작할 때 check_overrides로 이미 검사했다. 여기서 다시 검사하는 것은
        #    score_run을 바로 부르는 경우(테스트 등)에도 잘못된 값이 저장되지 않게 하려는 것이다
        if qid in overrides:
            verdict = check_overrides({qid: q}, {qid: overrides[qid]})[qid]
            report.overridden += 1
            if (old is not None and old.overridden and old.verdict == verdict
                    and old.question_sha == question_fingerprint(q)):
                continue  # 같은 내용·같은 기준이 이미 있으면 다시 쓰지 않는다(기준이 바뀌면 점수를 다시 계산해 쓴다)
            accuracy = accuracy_score(q, verdict)
            write(base(qid, status="scored", verdict=verdict, overridden=True, accuracy=accuracy,
                       success=is_success(q, verdict, accuracy)))
            continue

        # 2) 생성 실패: 후보 모델의 실패이므로 채점 모델 없이 "실패"로 센다
        if answer.error is not None:
            report.generation_errors += 1
            if (old is not None and old.status == "generation_error"
                    and old.question_sha == question_fingerprint(q)):
                continue  # 같은 기준으로 이미 적었으면 다시 쓰지 않는다
            accuracy = 0 if q.must_answer else None
            write(base(qid, status="generation_error", accuracy=accuracy, success=False))
            continue

        # 3) 이미 채점한 문항은 건너뛴다(이어서 채점). 단, 답변이나 문항(채점 기준)이 바뀌었으면 다시 채점한다
        if _already_scored(old, overrides, q, answer):
            report.skipped += 1
            continue

        # 4) 채점 모델을 부르지 않는 모드
        if not call:
            continue

        # 5) 입력이 너무 길면 보내지 않는다
        prompt = build_judge_prompt(q, answer)
        input_estimate = estimate_input_tokens(prompt)
        if input_estimate > config.max_input_tokens:
            report.unscored += 1
            write(base(qid, status="unscored", unscored_reason="입력이 너무 김"))
            continue

        # 6~9) 채점 모델 호출 (형식 오류면 한 번 더)
        verdict, reason, tokens_in, tokens_out, cost, stopped = _judge_with_retry(
            q, prompt, input_estimate, judge, config, budget, report)
        usage = dict(judge_input_tokens=tokens_in, judge_output_tokens=tokens_out, judge_cost_usd=cost)
        if stopped:  # 상한 또는 전체 중지 오류
            if cost > 0:
                # 멈추기 전에 이미 돈을 썼으면 그 비용을 남긴다(다음 실행에서 이 문항부터 다시 채점)
                report.unscored += 1
                write(base(qid, status="unscored", unscored_reason=reason, **usage))
            break
        if verdict is None:
            report.unscored += 1
            write(base(qid, status="unscored", unscored_reason=reason, **usage))
            continue
        accuracy = accuracy_score(q, verdict)
        report.scored += 1
        write(base(qid, status="scored", verdict=verdict, accuracy=accuracy,
                   success=is_success(q, verdict, accuracy), **usage))

    report.spent_usd = budget.spent_usd - start_spent
    return report


def _judge_with_retry(question: Question, prompt: str, input_estimate: int, judge: Judge, config: JudgeConfig,
                      budget: Budget, report: ScoreReport):
    """채점 모델을 최대 2번 부른다.

    돌려주는 값: (정리된 Verdict 또는 None, 채점 못 한 이유, 입력 토큰 합, 출력 토큰 합, 비용 합, 멈춤 여부).
    상한에 걸리거나 전체 중지 오류가 나면 report에 적고 멈춤 여부를 True로 돌려준다.
    이때도 앞 시도에서 쓴 비용은 돌려주어, 부른 쪽이 기록할 수 있게 한다.
    """
    price = config.judge_price
    if price is None:
        raise EvalInputError("설정 파일에 채점 모델 단가를 적으세요")
    max_cost = call_cost_usd(price, input_estimate, config.max_output_tokens)
    tokens_in = tokens_out = 0
    cost = 0.0
    for _ in range(MAX_ATTEMPTS):
        # 보내기 전에 "쓴 돈 + 이번 최대 비용"이 상한 안인지 확인
        if not budget.can_afford(max_cost):
            report.stopped_by_budget = True
            return None, "비용 상한으로 멈춤", tokens_in, tokens_out, cost, True
        try:
            report.called += 1
            result: JudgeResult = judge.judge(prompt)
        except JudgeFatalError as error:
            report.fatal_error = str(error)
            return None, "전체 중지 오류", tokens_in, tokens_out, cost, True
        except JudgeCallError as error:
            return None, f"API 오류: {error}", tokens_in, tokens_out, cost, False
        # 실제 사용량으로 비용을 더한다
        call_cost = call_cost_usd(price, result.input_tokens, result.output_tokens)
        budget.add(call_cost)
        tokens_in += result.input_tokens
        tokens_out += result.output_tokens
        cost += call_cost
        if result.verdict is None:
            continue  # 형식 오류 → 한 번 더
        try:
            return validate_verdict(question, result.verdict), None, tokens_in, tokens_out, cost, False
        except InvalidVerdict:
            continue  # 문항과 안 맞는 응답(예: 없는 번호) → 한 번 더
    return None, "채점 모델 응답 형식 오류", tokens_in, tokens_out, cost, False
