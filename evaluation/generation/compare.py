"""여러 실행의 summary.json을 비교하고 V1 통과 여부를 판정한다(설계 5-10).

summary.json에는 숫자와 설정만 있으므로, 이 파일이 만드는 비교 표는 노션이나 보고서에 그대로 올려도 된다.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from .files import _read_text
from .schema import CATEGORY_ORDER, EvalInputError

# 표에서 쓰는 유형 약자 (질문 ID의 글자와 같다: T-F-01 → F)
SHORT_NAMES = {
    "simple_fact": "F",
    "single_document": "S",
    "multi_document": "M",
    "not_in_document": "N",
    "follow_up": "C",
}
CATEGORY_LABELS = {
    "simple_fact": "단순 사실",
    "single_document": "단일 문서",
    "multi_document": "여러 문서",
    "not_in_document": "문서에 없음",
    "follow_up": "후속 질문",
}
# 표에 보여 줄 지표와 열 이름
METRIC_COLUMNS = (
    ("accuracy_pct", "정확성"),
    ("faithfulness_pct", "충실성"),
    ("correct_refusal_pct", "올바른 거절"),
    ("wrong_refusal_pct", "잘못된 거절"),
    ("context_kept_pct", "맥락 유지"),
)


@dataclass(frozen=True)
class CompareRow:
    """비교 표의 한 줄 = 실행 하나."""
    run_id: str
    created_at: str
    changed: str
    success: dict[str, int]              # 유형별 성공 수
    metrics: dict                        # summary.json의 metrics 그대로
    judge_cost_usd: float
    verdict: str                         # "기준", "통과", "실패", "보류"
    failed_categories: tuple[str, ...]   # "실패"일 때 기준에 못 미친 유형


def load_summaries(runs_dir: Path) -> list[dict]:
    """runs_dir/*/generation/summary.json을 모두 읽는다. 폴더가 없으면 빈 목록. 요약이 없는 실험은 건너뛴다."""
    if not runs_dir.is_dir():
        return []
    summaries = []
    for path in sorted(runs_dir.glob("*/generation/summary.json")):
        try:
            summaries.append(json.loads(_read_text(path)))
        except json.JSONDecodeError as e:
            raise EvalInputError(
                f"{path.parent.parent.name}/generation/summary.json을 읽을 수 없습니다({e.msg}). "
                f"그 실행에서 score를 다시 실행하면 새로 만들어집니다.") from None
    return summaries


def group_key(summary: dict) -> tuple[str, str | None, str, str, str, str]:
    """비교해도 되는 실행끼리 묶는 열쇠. 이 여섯 가지가 같아야 점수를 비교할 수 있다.

    question_set_sha: 질문셋 내용의 지문. 정답셋을 고치기 전과 후의 실행은 이름(V1)이 같아도 다른 묶음이 된다.
    이 값이 생기기 전에 만든 summary.json에는 없으므로 get으로 읽는다(None끼리 한 묶음).
    """
    judge = summary["judge"]
    return (summary["question_set"], summary.get("question_set_sha"), judge["model"], judge["reasoning_effort"],
            judge["prompt_version"], summary["context_mode"])


def _ordered_categories(names) -> list[str]:
    """CATEGORY_ORDER 순서로, 그 밖의 유형은 뒤에."""
    names = list(dict.fromkeys(names))
    return sorted(names, key=lambda c: CATEGORY_ORDER.index(c) if c in CATEGORY_ORDER else len(CATEGORY_ORDER))


def _success_counts(summary: dict) -> dict[str, int]:
    return {category: counts["success"] for category, counts in summary["success_by_category"].items()}


def judge_group(summaries: list[dict], margin: int) -> list[CompareRow]:
    """같은 묶음의 실행들을 날짜 순서로 판정한다.

    - 채점 못 한 문항이나 답변 파일에 없는 문항이 있는 실행(v1_ready가 false) → "보류". 최고 기록에도 넣지 않는다.
    - 보류가 아닌 첫 실행 → "기준"
    - 그다음 실행 → 모든 유형에서 "성공 수 ≥ 앞선 실행들의 최고 기록 − margin"이면 "통과", 아니면 "실패"
    - 최고 기록은 "기준"과 "통과"한 실행에서만 올린다. 실패한 실행의 점수가 다음 실험의 기준이 되면 안 되기 때문이다.
      (실패한 실행의 점수는 표에 그대로 나오므로 참고는 할 수 있다)
    """
    rows = []
    best: dict[str, int] = {}  # 유형별 최고 기록
    for s in sorted(summaries, key=lambda s: s["created_at"]):
        success = _success_counts(s)
        failed: list[str] = []
        if not s["v1_ready"]:
            verdict = "보류"
        elif not best:
            verdict = "기준"
        else:
            # 앞선 실행에 있던 유형이 이번 실행에 없으면 성공 0개로 본다
            for category in _ordered_categories([*best, *success]):
                if success.get(category, 0) < best.get(category, 0) - margin:
                    failed.append(category)
            verdict = "실패" if failed else "통과"
        if verdict in ("기준", "통과"):  # 실패·보류한 실행은 최고 기록을 올리지 않는다
            for category, count in success.items():
                best[category] = max(best.get(category, 0), count)
        rows.append(CompareRow(
            run_id=s["run_id"], created_at=s["created_at"], changed=s.get("changed", ""),
            success=success, metrics=s.get("metrics", {}), judge_cost_usd=s["cost_usd"]["judge"],
            verdict=verdict, failed_categories=tuple(failed)))
    return rows


def total_judge_cost(summaries: list[dict]) -> float:
    """지금까지 모든 실행의 채점 비용 합계(달러)."""
    return sum(s["cost_usd"]["judge"] for s in summaries)


def _cell(text: str) -> str:
    """마크다운 표 칸에 넣을 글. 줄바꿈과 | 는 표를 깨뜨리므로 바꾼다."""
    return str(text).replace("|", "\\|").replace("\n", " ")


def _pct(value) -> str:
    return "-" if value is None else f"{value:.1f}"


def _short(category: str) -> str:
    return SHORT_NAMES.get(category, category)


def format_report(summaries: list[dict], margin: int) -> str:
    """묶음마다 제목과 마크다운 표를 만들고, 맨 아래에 채점 비용 합계를 적는다."""
    lines = [
        "# 생성 평가 실행 비교",
        "",
        "유형: " + ", ".join(f"{_short(c)} {CATEGORY_LABELS[c]}" for c in CATEGORY_ORDER),
        f"판정: 모든 유형에서 성공 수 ≥ 앞선 실행들의 최고 기록 − {margin} 이면 통과. "
        "최고 기록은 기준과 통과한 실행에서만 올립니다. "
        "채점 못 한 문항이나 답변이 빠진 문항이 있으면 보류.",
        "",
    ]
    groups: dict[tuple, list[dict]] = {}
    for s in summaries:
        groups.setdefault(group_key(s), []).append(s)
    if not groups:
        lines += ["비교할 실행이 없습니다. 먼저 score로 채점하세요.", ""]

    # 묶음은 가장 먼저 돌린 실행의 날짜 순서로
    for key, members in sorted(groups.items(), key=lambda kv: min(s["created_at"] for s in kv[1])):
        question_set, question_set_sha, model, effort, prompt_version, context_mode = key
        rows = judge_group(members, margin)
        categories = _ordered_categories(c for s in members for c in s["success_by_category"])
        # 같은 V1이라도 정답셋을 고쳤으면 다른 표가 되므로, 지문 앞 8자리로 구별해 보여 준다
        sha_label = f" ({question_set_sha[:8]})" if question_set_sha else ""
        lines += [f"## {question_set}{sha_label} · 채점 모델 {model} (추론 {effort}) · 프롬프트 {prompt_version} · 자료 {context_mode}", ""]
        header = ["실행", "날짜", "바꾼 것", *[_short(c) for c in categories],
                  *[name for _, name in METRIC_COLUMNS], "채점 비용", "판정"]
        lines += ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
        for row in rows:
            verdict = row.verdict
            if row.failed_categories:
                verdict += " (" + ", ".join(_short(c) for c in row.failed_categories) + ")"
            cells = [row.run_id, row.created_at[:16].replace("T", " "), row.changed,
                     *[str(row.success.get(c, "-")) for c in categories],
                     *[_pct(row.metrics.get(name)) for name, _ in METRIC_COLUMNS],
                     f"${row.judge_cost_usd:.4f}", verdict]
            lines.append("| " + " | ".join(_cell(c) for c in cells) + " |")
        lines.append("")

    lines.append(f"지금까지 채점에 쓴 돈: ${total_judge_cost(summaries):.4f}")
    return "\n".join(lines) + "\n"
