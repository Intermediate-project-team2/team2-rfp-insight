"""생성 평가에서 주고받는 데이터의 형식."""

from dataclasses import asdict, dataclass, field

from pydantic import BaseModel

# 질문 유형을 보여 주거나 돌아가며 고를 때 쓰는 순서
CATEGORY_ORDER = ("simple_fact", "single_document", "multi_document", "not_in_document", "follow_up")

QUESTION_FIELDS = (
    "qid", "category", "history", "question", "answerable", "expected_behavior", "reference_answer",
    "key_facts", "must_not", "min_key_facts", "required_key_facts", "scoring_note", "evidence",
    "absence_check",
)


class EvalInputError(ValueError):
    """입력 파일 문제. 메시지는 사용자에게 그대로 보여 줄 수 있다(글 내용은 넣지 않는다)."""


@dataclass(frozen=True)
class Question:
    """질문셋의 문항 하나. 필드 뜻은 data/evaluation/v1/README.md에 있다."""

    qid: str
    category: str
    history: tuple[dict, ...]
    question: str
    answerable: str
    expected_behavior: str
    reference_answer: str
    key_facts: tuple[str, ...]
    must_not: tuple[str, ...]
    min_key_facts: int | None
    required_key_facts: tuple[str, ...]
    scoring_note: str
    evidence: tuple[dict, ...]
    absence_check: dict | None

    @classmethod
    def from_dict(cls, raw: dict) -> "Question":
        missing = [name for name in QUESTION_FIELDS if name not in raw]
        if missing:
            qid = raw.get("qid", "?")
            raise EvalInputError(f"질문셋의 {qid}: '{missing[0]}' 필드가 없습니다")
        return cls(
            qid=raw["qid"],
            category=raw["category"],
            history=tuple(raw["history"]),
            question=raw["question"],
            answerable=raw["answerable"],
            expected_behavior=raw["expected_behavior"],
            reference_answer=raw["reference_answer"],
            key_facts=tuple(raw["key_facts"]),
            must_not=tuple(raw["must_not"]),
            min_key_facts=raw["min_key_facts"],
            required_key_facts=tuple(raw["required_key_facts"]),
            scoring_note=raw["scoring_note"],
            evidence=tuple(raw["evidence"]),
            absence_check=raw["absence_check"],
        )

    @property
    def needed_key_facts(self) -> int:
        """정답(2점)에 필요한 key_facts 개수. min_key_facts가 null이면 전부."""
        return self.min_key_facts if self.min_key_facts is not None else len(self.key_facts)

    @property
    def required_indices(self) -> tuple[int, ...]:
        """required_key_facts가 key_facts의 몇 번째(1부터)인지."""
        numbers = []
        for fact in self.required_key_facts:
            if fact not in self.key_facts:
                raise EvalInputError(f"질문셋의 {self.qid}: required_key_facts가 key_facts에 없습니다")
            numbers.append(self.key_facts.index(fact) + 1)
        return tuple(numbers)

    @property
    def must_answer(self) -> bool:
        """문서를 보고 (전부 또는 일부) 답해야 하는 문항인지."""
        return self.answerable in ("yes", "partial")


class Verdict(BaseModel):
    """심판이 돌려주는 JSON. Structured Outputs의 strict 모드를 위해 모든 필드에 기본값을 두지 않는다."""

    reason: str
    refused: bool
    must_not_hit: bool
    matched_key_facts: list[int]
    faithful: bool | None
    unsupported_claims: list[str]
    context_kept: bool | None


@dataclass(frozen=True)
class Context:
    """모델에게 준 자료 하나. 메타데이터·요약 도구의 결과는 chunk_id가 None이다."""

    chunk_id: str | None
    doc_id: str
    text: str


@dataclass(frozen=True)
class Answer:
    """답변 파일(answers.jsonl)의 한 줄."""

    qid: str
    answer: str | None
    contexts: tuple[Context, ...]
    model: str | None
    latency_sec: float | None
    input_tokens: int | None
    output_tokens: int | None
    error: str | None


@dataclass(frozen=True)
class RunInfo:
    """실험 설정(run_info.json). raw에는 파일 내용 전체가 들어 있다."""

    run_id: str
    created_at: str
    question_set: str
    context_mode: str
    changed: str
    raw: dict = field(compare=False)


@dataclass
class Judgment:
    """문항 하나의 채점 결과(judgments.jsonl의 한 줄)."""

    qid: str
    category: str
    expected_behavior: str
    status: str  # "scored" | "unscored" | "generation_error"
    verdict: Verdict | None
    overridden: bool
    accuracy: int | None
    success: bool | None
    unscored_reason: str | None
    judge_model: str | None
    judge_prompt_version: str | None
    judge_reasoning_effort: str | None
    judge_input_tokens: int
    judge_output_tokens: int
    judge_cost_usd: float
    scored_at: str

    def to_dict(self) -> dict:
        data = asdict(self)
        data["verdict"] = self.verdict.model_dump() if self.verdict is not None else None
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Judgment":
        values = dict(data)
        if values.get("verdict") is not None:
            values["verdict"] = Verdict.model_validate(values["verdict"])
        return cls(**values)
