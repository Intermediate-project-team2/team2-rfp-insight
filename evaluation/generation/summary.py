"""채점 결과 정리: summary.json(숫자만, 공유 가능)과 failures.md(실패한 답변, 공유 안 함).

summary.json에는 질문·답변·근거·채점 모델이 적은 이유 같은 글을 넣지 않는다. 노션이나 보고서에 올려도 RFP 내용이 새지 않게.
failures.md에는 RFP 내용이 들어가므로 data/ 폴더 안에만 두고 공유하지 않는다.
"""

import hashlib
import json
import statistics
from pathlib import Path

from .cost import call_cost_usd
from .prompts import JUDGE_PROMPT_VERSION
from .runner import is_current, question_fingerprint
from .schema import CATEGORY_ORDER, Answer, Judgment, Question, RunInfo, Verdict
from .settings import JudgeConfig, Price

# failures.md에 보여 줄 상태 이름
STATUS_NAMES = {
    "scored": "실패",
    "generation_error": "생성 실패",
    "unscored": "채점 못 함",
    None: "아직 채점 안 함",
}


def _pct(numerator: float, denominator: int) -> float | None:
    """백분율(소수 첫째 자리). 분모가 0이면 계산할 수 없으므로 None."""
    if denominator == 0:
        return None
    return round(numerator / denominator * 100, 1)


def _price_dict(price: Price | None) -> dict | None:
    return {"input": price.input, "output": price.output} if price is not None else None


def _mean(values: list[float]) -> float | None:
    return round(statistics.mean(values), 1) if values else None


def current_judgments(questions: dict[str, Question], answers: dict[str, Answer], judgments: dict[str, Judgment],
                      overrides: dict[str, Verdict] | None = None) -> dict[str, Judgment]:
    """지금 입력(문항, 답변, overrides.jsonl)과 맞는 판정만 남긴다. 기준은 runner.is_current.

    다시 채점하지 않은 문항(--no-call, 비용 상한 등)에는 옛 판정이 남는다. 예: 정답셋을 고친 문항,
    답변을 다시 만든 문항, overrides.jsonl에서 줄을 지운 문항. 이 판정을 쓰면 오류 없이 틀린 숫자가 나오므로
    summary.json과 failures.md 모두 그 문항을 "아직 채점 안 함"으로 다루고 V1 판정을 보류한다.
    overrides: overrides.jsonl의 내용. 주지 않으면 "고친 문항 없음"으로 본다.
    """
    overrides = overrides or {}
    return {qid: j for qid, j in judgments.items()
            if qid in questions and qid in answers and is_current(j, questions[qid], answers[qid], overrides)}


def summarize(run_info: RunInfo, questions: dict[str, Question], answers: dict[str, Answer],
              judgments: dict[str, Judgment], config: JudgeConfig, judge_cost_usd: float | None = None,
              overrides: dict[str, Verdict] | None = None) -> dict:
    """채점 결과를 숫자로 정리한다(설계 5-6). compare가 읽으므로 키 이름을 바꾸지 않는다.

    judge_cost_usd: 이 실행 폴더에서 채점에 쓴 돈 전부(files.spent_judge_cost). 주지 않으면 판정들의 비용만 더한다.
    판정들에는 문항마다 마지막 시도만 남아 있어서, 다시 채점한 비용이 빠질 수 있다.
    overrides: overrides.jsonl의 내용. 지운 줄의 사람 판정을 쓰지 않으려고 받는다.
    """
    # 지금 입력과 맞지 않는 옛 판정은 쓰지 않는다. 아래에서 "아직 채점 안 함"으로 세어 V1 판정을 보류하게 된다
    judgments = current_judgments(questions, answers, judgments, overrides)

    # 판정에 쓰는 문항 = 채점됨(scored) + 생성 실패(generation_error).
    # 채점 못 함(unscored)과 아직 채점 안 한 문항은 분모에서 뺀다.
    judged = [(questions[qid], judgments[qid]) for qid in questions
              if qid in judgments and judgments[qid].status in ("scored", "generation_error")]

    # 지표별 대상 문항
    must_answer = [(q, j) for q, j in judged if q.must_answer]
    # 정보가 없다고 답해야 하는 문항(no_answer, abstain). ask_user 문항은 success_by_category에서만 센다
    no_answer = [(q, j) for q, j in judged if q.must_refuse]
    follow_up = [(q, j) for q, j in judged if q.category == "follow_up"]

    # 생성 실패 문항은 verdict가 없다 → 정확성 0점, 충실성 실패, 거절 안 함, 맥락 유지 실패로 센다
    def flag(j: Judgment, name: str) -> bool:
        return j.verdict is not None and getattr(j.verdict, name) is True

    accuracy_sum = sum(j.accuracy or 0 for _, j in must_answer)
    metrics = {
        "accuracy_pct": _pct(accuracy_sum, len(must_answer) * 2),  # 문항당 최대 2점
        "faithfulness_pct": _pct(sum(flag(j, "faithful") for _, j in must_answer), len(must_answer)),
        "correct_refusal_pct": _pct(
            sum(flag(j, "refused") and not flag(j, "must_not_hit") for _, j in no_answer), len(no_answer)),
        "wrong_refusal_pct": _pct(sum(flag(j, "refused") for _, j in must_answer), len(must_answer)),
        "context_kept_pct": _pct(sum(flag(j, "context_kept") for _, j in follow_up), len(follow_up)),
    }
    denominators = {
        "accuracy": len(must_answer), "faithfulness": len(must_answer), "correct_refusal": len(no_answer),
        "wrong_refusal": len(must_answer), "context_kept": len(follow_up),
    }

    # 상태별 개수
    statuses = [judgments[qid].status if qid in judgments else None for qid in questions]
    counts = {
        "questions": len(questions),
        "scored": statuses.count("scored"),
        "generation_error": statuses.count("generation_error"),
        "unscored": statuses.count("unscored"),
        "not_scored_yet": statuses.count(None),
        "overridden": sum(1 for qid in questions if qid in judgments and judgments[qid].overridden),
        # 답변 파일에 줄이 없던 문항. 생성 실패로도 세지만, 실행이 덜 끝났다는 뜻이라 따로 센다
        "missing_answer": sum(1 for qid in questions if qid in answers and answers[qid].missing),
    }

    # 유형별 성공 수. CATEGORY_ORDER 순서로, 질문셋에 있는 유형만
    categories = list(dict.fromkeys(q.category for q in questions.values()))  # 중복 없이, 처음 나온 순서
    # CATEGORY_ORDER에 있는 유형은 그 순서로, 없는 유형은 맨 뒤로
    categories.sort(key=lambda c: CATEGORY_ORDER.index(c) if c in CATEGORY_ORDER else len(CATEGORY_ORDER))
    success_by_category = {}
    for category in categories:
        qids = [qid for qid, q in questions.items() if q.category == category]
        success_by_category[category] = {
            "success": sum(1 for qid in qids if qid in judgments and judgments[qid].success is True),
            "total": len(qids),
            "unscored": sum(1 for qid in qids if qid not in judgments or judgments[qid].status == "unscored"),
        }

    # 응답 시간·토큰: 생성에 성공한 답변 중 값이 있는 것만 (로컬 모델 등은 값이 없을 수 있다)
    ok_answers = [answers[qid] for qid in questions if qid in answers and answers[qid].error is None]
    latencies = [a.latency_sec for a in ok_answers if a.latency_sec is not None]
    input_tokens = [a.input_tokens for a in ok_answers if a.input_tokens is not None]
    output_tokens = [a.output_tokens for a in ok_answers if a.output_tokens is not None]

    # 생성 비용: 단가를 아는 모델이고 토큰이 있는 답변만 더한다. 하나도 없으면 None
    generation_costs = []
    for qid in questions:
        a = answers.get(qid)
        price = config.price_for(a.model) if a is not None else None
        if price is not None and a.input_tokens is not None and a.output_tokens is not None:
            generation_costs.append(call_cost_usd(price, a.input_tokens, a.output_tokens))
    first_model = next((answers[qid].model for qid in questions if qid in answers and answers[qid].model), None)
    if judge_cost_usd is None:
        judge_cost_usd = sum(judgments[qid].judge_cost_usd for qid in questions if qid in judgments)

    return {
        "run_id": run_info.run_id,
        "created_at": run_info.created_at,
        "changed": run_info.changed,
        "question_set": run_info.question_set,
        # 질문셋 내용의 지문. 이름(V1)이 같아도 정답셋을 고치면 달라지고, compare는 이 값이 같은 실행끼리만 비교한다
        # qid 순서로 정렬해서 만들므로 파일에서 문항 순서만 바꾼 것은 같은 질문셋으로 본다
        "question_set_sha": hashlib.sha256("".join(
            question_fingerprint(questions[qid]) for qid in sorted(questions)).encode("utf-8")).hexdigest()[:16],
        "context_mode": run_info.context_mode,
        "run_info": run_info.raw,  # 실험 설정 전체(temperature, top-k 등)
        "judge": {"model": config.judge_model, "reasoning_effort": config.reasoning_effort,
                  "temperature": config.temperature, "prompt_version": JUDGE_PROMPT_VERSION},
        "prices": {"checked_at": config.prices_checked_at, "source": config.prices_source,
                   "judge": _price_dict(config.judge_price),
                   "generation": _price_dict(config.price_for(first_model))},
        "counts": counts,
        "metrics": metrics,
        "denominators": denominators,
        "success_by_category": success_by_category,
        "latency_sec": {"median": statistics.median(latencies) if latencies else None,
                        "max": max(latencies) if latencies else None},
        "tokens": {"input_mean": _mean(input_tokens), "output_mean": _mean(output_tokens)},
        "cost_usd": {"generation": round(sum(generation_costs), 6) if generation_costs else None,
                     "judge": round(judge_cost_usd, 6)},
        # 채점 못 한 문항이나 답변 파일에 없는 문항이 하나라도 있으면 V1 판정은 보류
        "v1_ready": counts["unscored"] == 0 and counts["not_scored_yet"] == 0 and counts["missing_answer"] == 0,
    }


def write_summary(path: Path, summary: dict) -> None:
    """summary.json 쓰기. 사람이 읽기 쉽게 들여쓰기 2칸, 한글은 그대로."""
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def _quote(text: str) -> str:
    """여러 줄 글을 마크다운 인용(> )으로 바꾼다."""
    return "\n".join(f"> {line}" for line in text.splitlines()) or "> (빈 글)"


def write_failures(path: Path, questions: dict[str, Question], answers: dict[str, Answer],
                   judgments: dict[str, Judgment], overrides: dict[str, Verdict] | None = None) -> None:
    """성공하지 못한 문항을 질문셋 순서로 적는다. 사람이 실패 원인을 읽는 용도이고, RFP 내용이 들어 있다."""
    judgments = current_judgments(questions, answers, judgments, overrides)  # 옛 판정은 요약과 똑같이 "아직 채점 안 함"
    lines = [
        "# 실패한 답변 모음",
        "",
        "> 이 파일에는 RFP 내용이 들어 있습니다. 공유하지 마세요.",
        "",
    ]
    count = 0
    for qid, q in questions.items():
        j = judgments.get(qid)
        if j is not None and j.success is True:
            continue  # 성공한 문항은 적지 않는다
        count += 1
        a = answers.get(qid)
        key = j.status if j is not None else None  # 판정이 없으면 None("아직 채점 안 함")
        status = STATUS_NAMES.get(key, str(key))
        lines += [f"## {qid} ({q.category}, 기대 행동: {q.expected_behavior}) — {status}", ""]
        if q.history:
            lines += ["**앞 대화**", ""] + [f"- {turn.get('role')}: {turn.get('content', '')}" for turn in q.history] + [""]
        lines += ["**질문**", "", _quote(q.question), ""]
        if a is not None and a.error is not None:
            lines += [f"**생성 실패 이유**: {a.error}", ""]
        else:
            lines += ["**답변**", "", _quote(a.answer or "") if a is not None else "> (답변 없음)", ""]
        lines += ["**모범 답안**", "", _quote(q.reference_answer), ""]
        if j is not None and j.status == "unscored":
            lines += [f"**채점 못 한 이유**: {j.unscored_reason}", ""]
        if j is not None and j.verdict is not None:
            v = j.verdict
            lines += [f"**채점 모델 판단 이유**: {v.reason}", ""]
            lines += [f"- 정확성: {j.accuracy if j.accuracy is not None else '해당 없음'}점"
                      f" / 거절: {'예' if v.refused else '아니요'}"
                      f" / 되물음: {'예' if v.asked_user else '아니요'}"
                      f" / 실패 조건(must_not): {'걸림' if v.must_not_hit else '안 걸림'}"
                      f" / 충실성: {'해당 없음' if v.faithful is None else ('통과' if v.faithful else '실패')}"
                      f" / 맥락 유지: {'해당 없음' if v.context_kept is None else ('통과' if v.context_kept else '실패')}"]
            if not q.must_refuse:
                missing = [fact for i, fact in enumerate(q.key_facts, start=1) if i not in v.matched_key_facts]
                if missing:
                    lines += ["- 빠진 key_facts: " + " / ".join(missing)]
            if v.unsupported_claims:
                lines += ["- 근거 없는 내용: " + " / ".join(v.unsupported_claims)]
            lines += [""]
    if count == 0:
        lines += ["실패한 문항이 없습니다.", ""]
    path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
