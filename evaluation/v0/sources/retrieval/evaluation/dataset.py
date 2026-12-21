"""평가 질문과 검색 라벨을 문항 ID(qid)로 연결하고 검증한다.

질문 파일의 해시와 라벨의 근거 참조를 검사하고, 검색 입력과 채점용 정답을
분리한다. 초기 평가 대상(F·S·M)과 평가 제외 사유를 제공하며, 기존 단일
근거 샘플도 같은 형식으로 변환한다. 파싱 원문과의 대조는 별도로 진행한다.
"""

import hashlib
import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from evaluation.question_sets import runtime_qid

V1 = Path(__file__).resolve().parents[1] / "data/evaluation/v1"
V0 = V1.with_name("v0")
QUESTION_CATEGORIES = dict(F="simple_fact", S="single_document", M="multi_document",
                           N="not_in_document", C="follow_up")
BASELINE = {"simple_fact", "single_document", "multi_document"} # 초기 베이스라인에서는 세 타입의 문서 유형만 검증
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Citation(BaseModel):
    doc_id: Text
    page: Annotated[int, Field(strict=True, ge=1)] | None
    quote: str = Field(pattern=r"\S")


class Question(BaseModel):
    qid: Text
    category: Text
    question: Text
    evidence: list[Citation]
    history: list[dict[str, str]] = Field(default_factory=list)
    min_key_facts: int | None = None


class Group(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    group_id: Text
    description: Text
    evidence_indices: list[Annotated[int, Field(ge=0)]] = Field(min_length=1)
    match_type: Literal["any", "all"]


class Label(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    evaluation_mode: Literal["standard", "multi_document", "conversational",
                             "no_answer", "no_retrieval"]
    relevant_doc_ids: list[Text]
    evidence_groups: list[Group]
    filters: dict[str, Text]
    filter_source: Literal["user", "query", "history", "ground_truth"] | None
    standalone_question: Text | None
    retrieval_tags: list[Literal["numeric", "exact_match", "semantic_match", "table",
                                "multi_evidence", "cross_page", "comparison", "similar_document"]]


class LabelRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    qid: Text
    retrieval: Label


@dataclass(frozen=True)
class SearchInput:
    question: str
    history: list[dict[str, str]]
    filters: dict[str, str]


@dataclass(frozen=True)
class Case:
    qid: str
    category: str
    search: SearchInput
    evidence: list[Citation]
    label: Label
    exclusion: str | None = None


@dataclass
class Dataset:
    cases: list[Case]

    @property
    def baseline(self) -> list[Case]:
        return [c for c in self.cases if c.category in BASELINE and not c.exclusion]

    @property
    def exclusions(self) -> Counter[str]:
        return Counter(c.exclusion for c in self.cases if c.exclusion)


def _unique(values, field):
    if len(values) != len(set(values)):
        raise ValueError(f"{field} 중복")


def _combine(q: Question, label: Label) -> Case:
    docs = label.relevant_doc_ids
    groups = label.evidence_groups
    mode = label.evaluation_mode
    _unique(docs, "문서 ID")
    _unique([(g.match_type, tuple(sorted(g.evidence_indices))) for g in groups], "근거 참조")
    _unique([g.group_id for g in groups], "그룹 ID")
    _unique(label.retrieval_tags, "태그")
    if bool(label.filters) != bool(label.filter_source):
        raise ValueError("필터와 출처가 일치하지 않습니다.")
    refs = set()
    for group in groups:
        _unique(group.evidence_indices, "인용 인덱스")
        for idx in group.evidence_indices:
            if idx >= len(q.evidence):
                raise ValueError(f"{group.group_id} 인용 범위 초과 {idx}")
            refs.add(q.evidence[idx].doc_id)
    if not refs.issubset(docs) or not set(docs).issubset({e.doc_id for e in q.evidence}):
        raise ValueError("인용 출처가 정답 문서 목록에 없습니다.")
    reason = None
    if mode in {"no_answer", "no_retrieval"}:
        if docs or groups:
            raise ValueError("부재·검색 불필요 문항의 정답 목록은 비워야 합니다.")
        reason = mode
    elif not docs or not groups or refs != set(docs):
        reason = "incomplete"
    elif q.min_key_facts is not None:
        reason = "review_min_key_facts"

    # 채점용 필터와 수동 재작성 질문은 기본 검색에 전달하지 않는다.
    filters = {} if label.filter_source == "ground_truth" else label.filters
    return Case(q.qid, q.category, SearchInput(q.question, q.history, filters),
                q.evidence, label, reason)


def load_v1(directory: Path = V1) -> Dataset:
    """원본 해시와 ID 집합을 검증하고 원본 문항 순서로 결합한다."""
    raw = (directory / "v1_questions_50.json").read_bytes()
    checksum = (directory / "v1_questions_50.sha256").read_text(encoding="utf-8").split()
    if not checksum or hashlib.sha256(raw).hexdigest() != checksum[0]:
        raise ValueError("원본 해시 불일치. 인용 순서를 재검토하세요.")
    questions = json.loads(raw)
    labels = json.loads((directory / "v1_retrieval_labels.json").read_text(encoding="utf-8"))
    if not isinstance(questions, list) or not isinstance(labels, list):
        raise ValueError("질문과 라벨은 JSON 배열이어야 합니다.")
    by_id = {}
    for line, row in enumerate(labels, 1):
        try:
            item = LabelRow.model_validate(row)
        except ValueError as exc:
            raise ValueError(f"라벨 {line}번째 항목 오류: {exc}") from exc
        if item.qid in by_id:
            raise ValueError(f"라벨 qid 중복 {item.qid}")
        by_id[item.qid] = item.retrieval

    cases = []
    seen = set()
    expected = {f"V1-{key}-{i:02}": cat for key, cat in QUESTION_CATEGORIES.items()
                for i in range(1, 11)}
    for row in questions:
        q = Question.model_validate(row)
        if q.qid in seen:
            raise ValueError(f"질문 qid 중복 {q.qid}")
        seen.add(q.qid)
        if expected.get(q.qid) != q.category or q.qid not in by_id:
            raise ValueError(f"{q.qid} 유형 또는 라벨 누락 확인")
        label = by_id[q.qid]
        mode = {"multi_document": "multi_document", "follow_up": "conversational"}.get(
            q.category, "standard")
        if row.get("expected_behavior") == "no_answer":
            mode = "no_answer"
        if q.qid == "V1-C-09":
            mode = "no_retrieval"
        if label.evaluation_mode != mode:
            raise ValueError(f"{q.qid} 평가 모드 불일치")
        try:
            cases.append(_combine(q, label))
        except ValueError as exc:
            raise ValueError(f"{q.qid}: {exc}") from exc
    if seen != set(by_id) or seen != set(expected):
        raise ValueError("V1 질문과 라벨의 qid 50개가 일치해야 합니다.")
    return Dataset(cases)


def load_v0(directory: Path = V0) -> Dataset:
    """V0의 자체 PDF 근거를 사용하며 검색 라벨을 V1에서 가져오지 않는다."""
    rows = json.loads((directory / "v0_questions_50.json").read_text(encoding="utf-8-sig"))
    if not isinstance(rows, list):
        raise ValueError("V0 질문은 JSON 배열이어야 합니다.")
    expected = {f"V0-{key}-{i:02}" for key in QUESTION_CATEGORIES for i in range(1, 11)}
    cases = {}
    for row in rows:
        q = Question.model_validate(row)
        qid = runtime_qid("V0", q.qid)
        if qid in cases or q.category != QUESTION_CATEGORIES[qid[3]]:
            raise ValueError(f"{qid}: 중복 문항 또는 유형 불일치")
        if bool(q.history) != (q.category == "follow_up"):
            raise ValueError(f"{qid}: 앞대화와 문항 유형이 일치하지 않습니다.")
        mode = {"multi_document": "multi_document", "follow_up": "conversational"}.get(
            q.category, "standard")
        if row["expected_behavior"] == "no_answer":
            mode = "no_answer"
        if bool(q.evidence) != (mode != "no_answer"):
            raise ValueError(f"{qid}: 답 가능 상태와 원문 근거가 일치하지 않습니다.")
        label = Label(
            evaluation_mode=mode,
            relevant_doc_ids=list(dict.fromkeys(e.doc_id for e in q.evidence)),
            evidence_groups=[
                Group(group_id=f"G{i + 1}", description="V0 PDF 인용", evidence_indices=[i],
                      match_type="all")
                for i in range(len(q.evidence))
            ],
            filters={}, filter_source=None, standalone_question=None, retrieval_tags=[],
        )
        cases[qid] = _combine(q.model_copy(update={"qid": qid}), label)
    if set(cases) != expected:
        raise ValueError("V0 질문은 유형별 10개씩 총 50개여야 합니다.")
    return Dataset(list(cases.values()))


def load_legacy(path: Path) -> Dataset:
    """기존 단일 근거 JSON 또는 JSONL 샘플을 같은 구조로 변환한다."""
    data = path.read_text(encoding="utf-8-sig")
    rows = ([json.loads(line) for line in data.splitlines() if line.strip()]
            if path.suffix == ".jsonl" else json.loads(data))
    if not isinstance(rows, list) or not rows:
        raise ValueError("빈 샘플 또는 잘못된 배열입니다.")
    cases = []
    for i, row in enumerate(rows, 1):
        try:
            citation = Citation(doc_id=row["doc_id"], page=row["page"], quote=row["evidence"])
            q = Question(qid=f"{path.stem}-{i:03}", category="simple_fact",
                         question=row["question"], evidence=[citation])
            filters = row.get("filters", {})
            label = Label(
                evaluation_mode="standard", relevant_doc_ids=[citation.doc_id],
                evidence_groups=[Group(group_id="G1", description="단일 근거",
                                       evidence_indices=[0], match_type="all")],
                filters=filters, filter_source="user" if filters else None,
                standalone_question=None, retrieval_tags=[])
            cases.append(_combine(q, label))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"{path.name} {i}번째 샘플 오류: {exc}") from exc
    return Dataset(cases)
