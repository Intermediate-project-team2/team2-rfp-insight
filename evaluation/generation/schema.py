"""생성 평가에서 주고받는 데이터의 형식.

JSON 파일을 읽으면 dict가 되는데, dict는 키 이름을 틀려도 실행해 보기 전까지 모른다.
그래서 파일에서 읽은 값을 아래 클래스로 바꿔서 쓴다. 예: q["qid"] 대신 q.qid
"""

from dataclasses import asdict, dataclass, field

# pydantic은 dataclass와 비슷하지만, 값의 형식을 검사하고, JSON으로 바꾸거나 JSON에서 읽는 기능이 있다.
# Verdict에서 사용한다. (dataclass는 JSON 변환 기능이 없다)
from pydantic import BaseModel

# 질문 유형을 보여 주거나 돌아가며 고를 때 쓰는 순서 (F, S, M, N, C)
CATEGORY_ORDER = ("simple_fact", "single_document", "multi_document", "not_in_document", "follow_up")

# 질문셋 문항에 꼭 있어야 하는 필드. 빠지면 읽을 때 바로 오류를 낸다.
# (version, status, review_note는 채점에 쓰지 않으므로 검사하지 않는다)
QUESTION_FIELDS = (
    "qid", "category", "history", "question", "answerable", "expected_behavior", "reference_answer",
    "key_facts", "must_not", "min_key_facts", "required_key_facts", "scoring_note", "evidence",
    "absence_check",
)


class EvalInputError(ValueError):
    """입력 파일 문제. 메시지는 사용자에게 그대로 보여 줄 수 있다(글 내용은 넣지 않는다)."""


# frozen=True: 한 번 만들면 값을 바꿀 수 없다. 채점 도중 실수로 질문셋을 고치는 일을 막는다.
@dataclass(frozen=True)
class Question:
    """질문셋의 문항 하나. 필드 뜻은 data/evaluation/v1/README.md에 있다."""

    qid: str
    category: str
    history: tuple[dict, ...]          # 맥락 유지 질문의 앞 대화. 없으면 빈 tuple
    question: str
    answerable: str                    # "yes" / "no" / "partial"
    expected_behavior: str             # "answer" / "correct_premise" / "partial_answer" / "no_answer"
    reference_answer: str
    key_facts: tuple[str, ...]         # 답변에 꼭 들어갈 내용
    must_not: tuple[str, ...]          # 답변에 있으면 실패인 내용
    min_key_facts: int | None          # 2점에 필요한 개수. None이면 전부
    required_key_facts: tuple[str, ...]
    scoring_note: str
    evidence: tuple[dict, ...]
    absence_check: dict | None

    @classmethod
    def from_dict(cls, raw: dict) -> "Question":
        """질문셋 JSON의 문항 하나(dict)를 Question으로 바꾼다."""
        missing = [name for name in QUESTION_FIELDS if name not in raw]
        if missing:
            qid = raw.get("qid", "?")
            raise EvalInputError(f"질문셋의 {qid}: '{missing[0]}' 필드가 없습니다")
        # JSON의 리스트는 바꿀 수 없는 tuple로 바꿔 둔다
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

    # @property: q.needed_key_facts 처럼 괄호 없이 꺼내 쓰는 계산값

    @property
    def needed_key_facts(self) -> int:
        """정답(2점)에 필요한 key_facts 개수. min_key_facts가 null이면 전부."""
        return self.min_key_facts if self.min_key_facts is not None else len(self.key_facts)

    @property
    def required_indices(self) -> tuple[int, ...]:
        """required_key_facts가 key_facts의 몇 번째(1부터)인지.

        채점 모델은 key_facts를 번호로 돌려주므로(예: [1, 3]) 비교하기 쉽게 번호로 바꿔 둔다.
        """
        numbers = []
        for fact in self.required_key_facts:
            if fact not in self.key_facts:
                raise EvalInputError(f"질문셋의 {self.qid}: required_key_facts가 key_facts에 없습니다")
            numbers.append(self.key_facts.index(fact) + 1)  # index는 0부터라 1을 더한다
        return tuple(numbers)

    @property
    def must_answer(self) -> bool:
        """문서를 보고 (전부 또는 일부) 답해야 하는 문항인지. 정확성·충실성의 분모를 셀 때 쓴다."""
        return self.answerable in ("yes", "partial")


# Verdict만 pydantic을 쓰는 이유:
# 1) ChatOpenAI의 Structured Outputs에 이 클래스를 넘기면 OpenAI가 이 모양의 JSON으로만 답한다
# 2) 값의 형식(bool, 정수 목록 등)을 자동으로 검사한다
class Verdict(BaseModel):
    """채점 모델이 돌려주는 JSON. Structured Outputs의 strict 모드를 위해 모든 필드에 기본값을 두지 않는다."""

    reason: str                        # 판단 이유 (두 문장 이내)
    refused: bool                      # "문서에 없다"고 답했는지
    must_not_hit: bool                 # must_not에 해당하는지
    matched_key_facts: list[int]       # 답변이 말한 key_facts의 번호 (1부터)
    faithful: bool | None              # 근거 없는 말이 없는지. no_answer 문항은 None
    unsupported_claims: list[str]      # faithful이 False일 때 근거 없는 내용
    context_kept: bool | None          # 앞 대화를 이어받았는지. 앞 대화가 없으면 None


@dataclass(frozen=True)
class Context:
    """모델에게 준 자료 하나. 메타데이터·요약 도구의 결과는 chunk_id가 None이다."""

    chunk_id: str | None
    doc_id: str
    text: str


@dataclass(frozen=True)
class Answer:
    """답변 파일(answers.jsonl)의 한 줄. 형식은 노션 "답변 파일 형식(초안)"을 따른다."""

    qid: str
    answer: str | None                 # 생성에 실패하면 None
    contexts: tuple[Context, ...]
    model: str | None
    latency_sec: float | None
    input_tokens: int | None
    output_tokens: int | None
    error: str | None                  # 생성 실패 메시지. 성공하면 None
    # 답변 파일에 이 문항의 줄이 아예 없어서 "생성 실패"로 채워 넣었는지.
    # 파일에 있는 생성 실패 줄(error가 있음)과 구별한다. 빠진 문항이 있으면 실행이 덜 끝난 것이므로 V1 판정을 보류한다.
    missing: bool = False


@dataclass(frozen=True)
class RunInfo:
    """실험 설정(run_info.json). 이름을 정해 둔 5개 필드 + 파일 내용 전체(raw)."""

    run_id: str
    created_at: str
    question_set: str                  # 예: "V1"
    context_mode: str                  # "gold"(정답 근거) / "retrieved"(실제 검색)
    changed: str                       # 이 실험에서 바꾼 것
    raw: dict = field(compare=False)   # temperature, top-k 등 나머지 설정. 요약에 그대로 옮긴다


@dataclass
class Judgment:
    """문항 하나의 채점 결과(judgments.jsonl의 한 줄)."""

    qid: str
    category: str
    expected_behavior: str
    status: str  # "scored"(채점됨) | "unscored"(채점 못 함) | "generation_error"(생성 실패)
    verdict: Verdict | None            # 채점 모델 응답. 생성 실패나 채점 못 함이면 None
    overridden: bool                   # 사람이 고친 값인지
    accuracy: int | None               # 정확성 0/1/2점. no_answer 문항은 None
    success: bool | None               # 문항별 성공 여부. 채점 못 함이면 None
    unscored_reason: str | None
    judge_model: str | None
    judge_prompt_version: str | None
    judge_reasoning_effort: str | None
    judge_input_tokens: int
    judge_output_tokens: int
    judge_cost_usd: float
    scored_at: str
    # 어떤 답변을 채점했는지 나타내는 지문(답변 글과 근거로 만든 해시 16자리, runner.answer_fingerprint).
    # 같은 실험 폴더의 답변을 다시 만들면 지문이 달라져서 다시 채점한다. 해시라서 RFP 글은 남지 않는다.
    # 이 칸이 생기기 전에 만든 judgments.jsonl에는 없으므로 기본값을 None으로 두고 맨 뒤에 둔다.
    answer_sha: str | None = None
    # 어떤 문항(채점 기준)으로 채점했는지 나타내는 지문(문항의 칸으로 만든 해시 16자리, runner.question_fingerprint).
    # 정답셋을 고치면 지문이 달라져서 다시 채점하고, 요약도 옛 기준의 점수를 쓰지 않는다. 기본값과 위치는 answer_sha와 같은 이유.
    question_sha: str | None = None

    def to_dict(self) -> dict:
        """파일에 쓰기 위해 dict로 바꾼다."""
        data = asdict(self)
        # verdict는 pydantic 객체라서 따로 dict로 바꾼다
        data["verdict"] = self.verdict.model_dump() if self.verdict is not None else None
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Judgment":
        """파일에서 읽은 dict를 Judgment로 되돌린다."""
        values = dict(data)
        if values.get("verdict") is not None:
            values["verdict"] = Verdict.model_validate(values["verdict"])
        return cls(**values)
