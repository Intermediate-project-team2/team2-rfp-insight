"""생성 평가의 파일 읽기·쓰기와 검사.

원칙: 잘못된 파일은 채점(돈이 드는 단계)을 시작하기 전에 멈추고,
몇 번째 줄의 어느 필드가 문제인지 알려 준다. 오류 메시지에는 답변 글이나 근거 조각을 넣지 않는다.
"""

import json
import re
from datetime import date, datetime
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from evaluation import runs

from .schema import (
    ANSWER_BEHAVIORS,
    ASK_BEHAVIOR,
    REFUSE_BEHAVIORS,
    Answer,
    Context,
    EvalInputError,
    Judgment,
    Question,
    RunInfo,
    Verdict,
)

# 질문셋 버전 → data 폴더 안의 위치. run_info.json에 남긴 질문셋 파일 위치(question_data.path)에 파일이 없거나
# 위치를 남기지 않은 실행에 쓴다(run_question_path).
QUESTION_SET_FILES = {
    "V0": ("evaluation", "v0", "v0_questions_50.json"),
    "V1": ("evaluation", "v1", "v1_questions_50.json"),
    "AG-V0": ("evaluation", "agent", "v0", "agent_v0_questions_50.json"),
}

# answers.jsonl: 꼭 있어야 하는 필드와, 없으면 None으로 두는 필드
ANSWER_REQUIRED = ("qid", "answer", "contexts", "error")
ANSWER_OPTIONAL = ("model", "latency_sec", "input_tokens", "output_tokens")
# run_info.json: 채점 코드가 읽으므로 이름을 정해 둔 필드
RUN_INFO_REQUIRED = ("run_id", "created_at", "question_set", "context_mode", "changed")
CONTEXT_MODES = ("gold", "retrieved")
# run_info.json의 created_at이 따라야 하는 형식: 2026-12-18T10:00:00 (시간대·소수점 초 없음)
# compare가 이 글자를 그대로 정렬해 기준 실행을 정하므로, 형식이 하나여야 글자 순서 = 시간 순서가 된다
# (\d 대신 [0-9]: \d는 다른 나라 숫자 글자도 받아서 글자 순서가 시간 순서와 달라질 수 있다)
CREATED_AT_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}")
# overrides.jsonl: 사람이 꼭 적어야 하는 필드 (reason, unsupported_claims는 없으면 기본값)
OVERRIDE_REQUIRED = ("qid", "refused", "must_not_hit", "matched_key_facts", "faithful", "context_kept")


# --- 실험 폴더의 파일 위치 ---

@dataclass(frozen=True)
class RunPaths:
    """실험 하나의 답변과 채점 결과({RFP_DATA_DIR}/runs/{실험 이름}/{generation 또는 agent}/) 파일 위치."""

    dir: Path
    answers: Path       # 답변 (홍식 님)
    run_info: Path      # 실험 설정 (홍식 님)
    judgments: Path     # 문항별 채점 결과 (RFP 내용 포함, 공유 안 함)
    overrides: Path     # 사람이 고친 값
    failures: Path      # 실패한 답변 모음 (RFP 내용 포함, 공유 안 함)
    summary: Path       # 숫자만 든 요약 (공유 가능)


def runs_dir(data_dir: Path) -> Path:
    """모든 실험 폴더가 들어 있는 곳({RFP_DATA_DIR}/runs/)."""
    return runs.runs_root(data_dir)


def run_paths(data_dir: Path, run_id: str, target: str = runs.GENERATION) -> RunPaths:
    """실험 이름과 대상(생성 베이스라인 또는 에이전트)으로 파일 위치를 정한다. 이름이나 대상이 규칙에 맞지 않으면 ValueError."""
    if target not in runs.ANSWER_TARGETS:
        raise ValueError(f"채점 대상은 {', '.join(runs.ANSWER_TARGETS)} 중 하나입니다: {target!r}")
    # Path의 / 는 폴더 경로를 이어 붙인다
    folder = runs.experiment_dir(data_dir, run_id) / target
    return RunPaths(
        dir=folder,
        answers=folder / "answers.jsonl",
        run_info=folder / "run_info.json",
        judgments=folder / "judgments.jsonl",
        overrides=folder / "overrides.jsonl",
        failures=folder / "failures.md",
        summary=folder / "summary.json",
    )


# --- 공통 도우미 (이름 앞의 _ 는 이 파일 안에서만 쓴다는 뜻) ---

def _read_text(path: Path) -> str:
    """BOM이 있어도 읽는다. 파일이 없으면 파일 이름만 알려 준다."""
    try:
        # utf-8-sig: 메모장 등이 파일 맨 앞에 붙이는 BOM을 무시하고 읽는다
        return path.read_text(encoding="utf-8-sig")
    except OSError:
        # from None: Python의 긴 오류 기록을 숨기고 우리 메시지만 보여 준다
        raise EvalInputError(f"파일을 읽을 수 없습니다: {path.name}") from None
    except UnicodeDecodeError:
        # Excel 등으로 저장하면 cp949(한국어 Windows 기본 인코딩)가 될 수 있다
        raise EvalInputError(not_utf8_message(path)) from None


def not_utf8_message(path: Path) -> str:
    """UTF-8이 아닌 파일을 만났을 때의 안내. settings.py에서도 같은 문장을 쓴다."""
    return f"{path.name}이(가) UTF-8이 아닙니다. 편집기에서 UTF-8로 다시 저장해 주세요."


def _decoded_lines(path: Path) -> list[tuple[int, str | None]]:
    """(줄 번호, 내용) 목록을 줄마다 따로 UTF-8로 읽어 만든다. UTF-8로 읽히지 않는 줄은 내용이 None이다.

    judgments.jsonl처럼 프로그램이 덧붙여 쓰는 파일에 쓴다. 쓰다가 멈추면 마지막 줄이 한글 글자(3바이트)의
    중간에서 끊길 수 있다. 파일 전체를 한 번에 읽으면 그 한 줄 때문에 멀쩡한 줄까지 모두 읽지 못하므로,
    어느 줄이 깨졌는지는 부르는 쪽이 정하게 줄마다 읽는다.
    줄은 줄바꿈(\n)으로만 나눈다. str.splitlines()는 U+2028 같은 유니코드 줄 구분 문자에서도 나누는데,
    JSON 저장(ensure_ascii=False)은 글 안의 그 문자를 그대로 쓰므로 한 줄이 둘로 쪼개진다.
    빈 줄은 뺀다. 줄 번호는 1부터.
    """
    try:
        data = path.read_bytes()
    except OSError:
        raise EvalInputError(f"파일을 읽을 수 없습니다: {path.name}") from None
    data = data.removeprefix(b"\xef\xbb\xbf")  # 메모장 등이 맨 앞에 붙이는 BOM
    lines: list[tuple[int, str | None]] = []
    for n, raw in enumerate(data.split(b"\n"), start=1):
        raw = raw.removesuffix(b"\r")  # Windows 줄바꿈(\r\n)의 \r
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            lines.append((n, None))
            continue
        if text.strip():
            lines.append((n, text))
    return lines


def _numbered_lines(path: Path) -> list[tuple[int, str]]:
    """(줄 번호, 내용) 목록. 빈 줄은 뺀다. 줄 번호는 1부터."""
    return [(n, line) for n, line in enumerate(_read_text(path).splitlines(), start=1) if line.strip()]


def _parse_line(path: Path, n: int, line: str) -> dict:
    """JSONL의 한 줄을 dict로 바꾼다. 깨졌으면 몇 번째 줄인지 알려 준다."""
    try:
        record = json.loads(line)
    except json.JSONDecodeError:
        raise EvalInputError(f"{path.name} {n}번째 줄: JSON 형식 오류") from None
    if not isinstance(record, dict):
        raise EvalInputError(f"{path.name} {n}번째 줄: JSON 객체여야 합니다")
    return record


def read_jsonl(path: Path) -> list[dict]:
    """JSONL을 읽는다. 깨진 줄이 있으면 몇 번째 줄인지 알려 준다."""
    return [_parse_line(path, n, line) for n, line in _numbered_lines(path)]


def read_appended_jsonl(path: Path) -> tuple[list[tuple[int, dict]], int | None]:
    """프로그램이 한 줄씩 덧붙여 쓰는 JSONL을 읽는다. (줄 번호, 내용) 목록과, 깨져서 버린 마지막 줄의 번호(없으면 None).

    마지막 줄만 깨졌으면 쓰다가 멈춘 것이므로 그 줄만 버린다. 중간 줄이 깨졌으면 파일이 망가진 것이라 멈춘다.
    줄마다 따로 읽으므로 한글 중간에서 끊긴 마지막 줄 때문에 전체가 막히지 않는다.
    """
    lines = _decoded_lines(path)
    records: list[tuple[int, dict]] = []
    for i, (n, line) in enumerate(lines):
        try:
            if line is None:
                raise EvalInputError(f"{path.name} {n}번째 줄: UTF-8로 읽을 수 없는 글자가 있습니다")
            records.append((n, _parse_line(path, n, line)))
        except EvalInputError:
            if i == len(lines) - 1:
                return records, n
            raise
    return records, None


def _fix_unfinished_tail(path: Path) -> None:
    """파일이 줄바꿈으로 끝나지 않으면 덧붙이기 전에 끝을 정리한다.

    우리는 항상 "한 줄 + 줄바꿈"을 한 번에 쓰므로, 줄바꿈 없이 끝난 마지막 줄은
    - JSON으로 읽히지 않으면: Ctrl+C로 쓰다가 멈춘 반쪽 줄이다 → 지운다(그 문항은 다시 채점한다)
    - JSON으로 읽히면: 편집기가 마지막 줄바꿈만 지운 것이다 → 줄바꿈만 더한다
    이렇게 하지 않으면 새 줄이 반쪽 줄 뒤에 붙어 둘 다 깨진다.
    """
    if not path.exists():
        return
    data = path.read_bytes()
    if not data or data.endswith(b"\n"):
        return
    cut = data.rfind(b"\n") + 1  # 마지막 줄이 시작하는 위치 (줄바꿈이 없으면 0)
    try:
        json.loads(data[cut:].decode("utf-8-sig"))
        path.write_bytes(data + b"\n")
    except ValueError:  # JSON 오류와 인코딩 오류 둘 다 ValueError의 한 종류다
        path.write_bytes(data[:cut])


def append_jsonl(path: Path, record: dict) -> None:
    """한 줄을 덧붙이고 바로 디스크에 쓴다. 중간에 멈춰도 이미 쓴 줄은 남는다."""
    _fix_unfinished_tail(path)
    # "a": 기존 내용 뒤에 덧붙이기. newline="\n": Windows에서도 줄바꿈을 LF로 저장한다
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")  # ensure_ascii=False: 한글을 그대로 저장
        f.flush()


def _require(record: dict, names: tuple[str, ...], where: str) -> None:
    """필수 필드가 다 있는지 검사한다. where에는 "answers.jsonl 3번째 줄" 같은 위치가 들어간다."""
    for name in names:
        if name not in record:
            raise EvalInputError(f"{where}: '{name}' 필드가 없습니다")


# --- 질문셋 ---

# 값의 종류 검사에 쓰는 이름과 조건. bool은 파이썬에서 int의 한 종류라서 따로 뺀다(true를 숫자로 받지 않게)
KIND_CHECKS = {
    "글자": lambda v: isinstance(v, str),
    "숫자": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "정수": lambda v: isinstance(v, int) and not isinstance(v, bool),
}
# answers.jsonl의 필드별 종류. 모두 null도 된다(answer·error는 성공/실패에 따라, 나머지는 모를 때)
ANSWER_KINDS = {"answer": "글자", "error": "글자", "model": "글자",
                "latency_sec": "숫자", "input_tokens": "정수", "output_tokens": "정수"}


def _check_kind(record: dict, name: str, kind: str, where: str, nullable: bool) -> None:
    """record[name]이 정한 종류인지 검사한다. 틀리면 값은 빼고(답변 글이 섞이지 않게) 필드 이름만 알려 준다."""
    value = record.get(name)
    if value is None and nullable:
        return
    if not KIND_CHECKS[kind](value):
        null_note = "(또는 null)" if nullable else ""
        raise EvalInputError(f"{where}: {name}는 {kind}{null_note}여야 합니다")


def question_set_path(data_dir: Path, question_set: str) -> Path:
    """run_info.json의 question_set 값으로 질문셋 파일 위치를 찾는다."""
    if question_set not in QUESTION_SET_FILES:
        raise EvalInputError(f"모르는 질문셋 버전입니다: {question_set}")
    return data_dir.joinpath(*QUESTION_SET_FILES[question_set])


def recorded_question_path(data_dir: Path, path: Path) -> str:
    """run_info.json에 남길 질문셋 파일 위치. 데이터 폴더 안이면 상대경로로 적어 다른 컴퓨터에서도 채점할 수 있게 한다."""
    path, root = path.resolve(), data_dir.resolve()
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)


def run_question_path(data_dir: Path, run_info: RunInfo) -> Path:
    """이 실행이 쓴 질문셋 파일. 남긴 위치에 파일이 없거나 위치를 남기지 않은 실행은 버전 이름으로 찾는다.

    데이터 폴더 밖의 질문셋으로 실행하면 그 컴퓨터의 절대경로가 남는다(recorded_question_path). 실행 결과를 받은
    다른 컴퓨터에는 그 경로가 없으므로, 이름을 아는 질문셋(QUESTION_SET_FILES)이면 자기 데이터 폴더의 정해진 위치에서 찾는다.
    이름을 모르는 질문셋은 남긴 위치를 그대로 돌려주어, 부르는 쪽이 그 파일이 없다고 알리게 한다.
    """
    question_data = run_info.raw.get("question_data")
    recorded = question_data.get("path") if isinstance(question_data, dict) else None
    if recorded:
        path = data_dir / recorded  # 절대경로면 data_dir은 무시된다
        if path.is_file() or run_info.question_set not in QUESTION_SET_FILES:
            return path
    return question_set_path(data_dir, run_info.question_set)


def question_set_version(path: Path) -> str:
    """질문셋의 이름. 모든 문항의 version이 같아야 한다. load_questions로 형식을 확인한 파일에 쓴다."""
    versions = {item.get("version") for item in json.loads(path.read_text(encoding="utf-8-sig"))}
    version = versions.pop() if len(versions) == 1 else None
    if not isinstance(version, str) or not version:
        raise EvalInputError(f"질문셋 파일의 모든 문항에 같은 version을 적어야 합니다: {path.name}")
    return version


def load_questions(path: Path) -> dict[str, Question]:
    """질문셋 JSON을 읽어 qid → Question으로 돌려준다(파일 순서 유지).

    답변 파일의 qid로 문항을 바로 찾을 수 있도록 dict로 돌려준다.
    """
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError:
        raise EvalInputError(f"질문셋 파일을 읽을 수 없습니다: {path.name}") from None
    except UnicodeDecodeError:
        raise EvalInputError(not_utf8_message(path)) from None
    except json.JSONDecodeError:
        raise EvalInputError(f"질문셋 파일의 JSON 형식이 잘못되었습니다: {path.name}") from None
    if not isinstance(raw, list):
        raise EvalInputError(f"질문셋 파일은 문항 리스트여야 합니다: {path.name}")

    questions: dict[str, Question] = {}
    for item in raw:
        question = Question.from_dict(item)
        if question.qid in questions:
            raise EvalInputError(f"질문셋에 같은 qid가 두 번 있습니다: {question.qid}")
        _check_scoring_fields(question)
        questions[question.qid] = question
    return questions


def _check_scoring_fields(question: Question) -> None:
    """점수 계산이 조용히 틀어지는 값을 채점 전에(돈을 쓰기 전에) 잡는다."""
    # 값은 쓰지 않지만 계산해 본다. required_key_facts가 key_facts에 없으면 여기서 오류가 난다.
    question.required_indices
    if question.expected_behavior not in (*ANSWER_BEHAVIORS, *REFUSE_BEHAVIORS, ASK_BEHAVIOR):
        # 모르는 값이면 정확성도 거절도 되묻기도 재지 않아 그 문항이 조용히 빠진다
        raise EvalInputError(f"질문셋의 {question.qid}: expected_behavior가 정해진 값이 아닙니다")
    if question.as_of_date is not None:
        try:
            date.fromisoformat(question.as_of_date)
        except (TypeError, ValueError):
            raise EvalInputError(f"질문셋의 {question.qid}: as_of_date는 YYYY-MM-DD 형식이어야 합니다") from None
    if not question.must_answer:
        return  # no_answer, abstain, ask_user 문항은 정확성을 재지 않는다
    count = len(question.key_facts)
    if count == 0:
        # 비어 있으면 아무것도 맞히지 못해도 "필요한 개수(0개)"를 채워 2점이 된다
        raise EvalInputError(f"질문셋의 {question.qid}: 답해야 하는 문항인데 key_facts가 비어 있습니다")
    minimum = question.min_key_facts
    if minimum is not None and not 1 <= minimum <= count:
        # 0이면 항상 2점, key_facts 개수보다 크면 절대 2점이 안 된다
        raise EvalInputError(f"질문셋의 {question.qid}: min_key_facts는 1부터 {count}(key_facts 개수)까지여야 합니다")


# --- 답변 파일 (홍식 님) ---

def _parse_contexts(raw, where: str) -> tuple[Context, ...]:
    """answers.jsonl의 contexts 리스트를 Context 목록으로 바꾼다."""
    if not isinstance(raw, list):
        raise EvalInputError(f"{where}: 'contexts'는 리스트여야 합니다")
    contexts = []
    for i, item in enumerate(raw, start=1):
        if not isinstance(item, dict) or "doc_id" not in item or "text" not in item:
            raise EvalInputError(f"{where}: contexts의 {i}번째 항목에 doc_id나 text가 없습니다")
        # null이나 숫자면 프롬프트에 "None" 같은 글자가 들어가므로 막는다
        if not isinstance(item["doc_id"], str) or not isinstance(item["text"], str):
            raise EvalInputError(f"{where}: contexts의 {i}번째 항목의 doc_id와 text는 글자여야 합니다")
        # chunk_id는 메타데이터·요약 도구 결과면 없거나 null이다
        contexts.append(Context(chunk_id=item.get("chunk_id"), doc_id=item["doc_id"], text=item["text"]))
    return tuple(contexts)


def load_answers(path: Path, questions: dict[str, Question]) -> tuple[dict[str, Answer], list[str]]:
    """답변 파일을 읽는다. 홍식 님과 형식이 바뀌면 이 함수만 고친다.

    돌려주는 dict는 질문셋 순서이고, 파일에 없는 문항은 생성 실패로 채운다.
    두 번째 값은 사용자에게 보여 줄 경고 문장 목록이다.
    """
    # 1단계: 파일의 줄을 하나씩 검사해서 found에 모은다
    found: dict[str, Answer] = {}
    for n, line in _numbered_lines(path):
        record = _parse_line(path, n, line)
        where = f"{path.name} {n}번째 줄"
        _require(record, ANSWER_REQUIRED, where)
        # qid는 null이 안 된다. 글자가 아니면(숫자, 목록 등) 아래 질문셋 찾기에서 Traceback이 나므로 먼저 막는다
        _check_kind(record, "qid", "글자", where, nullable=False)
        for name, kind in ANSWER_KINDS.items():
            _check_kind(record, name, kind, where, nullable=True)
        qid = record["qid"]
        if qid not in questions:
            raise EvalInputError(f"{where}: 질문셋에 없는 qid입니다: {qid}")
        if qid in found:
            raise EvalInputError(f"{where}: 같은 qid가 두 번 있습니다: {qid}")
        error = record["error"]
        if record["answer"] is None and error is None:
            # 답변도 오류도 없으면 생성 실패로 본다
            error = "답변이 비어 있음"
        found[qid] = Answer(
            qid=qid,
            answer=record["answer"],
            contexts=_parse_contexts(record["contexts"], where),
            error=error,
            # 선택 필드는 record.get으로 읽어서 없으면 None이 된다
            # (** 는 dict를 model=..., latency_sec=... 같은 인자로 풀어 넘긴다)
            **{name: record.get(name) for name in ANSWER_OPTIONAL},
        )

    # 2단계: 질문셋 순서로 다시 줄 세우고, 파일에 없는 문항은 생성 실패로 채운다.
    # 빠진 줄을 조용히 건너뛰면 45문항만 채점해도 멀쩡해 보이기 때문이다.
    answers: dict[str, Answer] = {}
    missing = []
    for qid in questions:
        if qid in found:
            answers[qid] = found[qid]
        else:
            missing.append(qid)
            answers[qid] = Answer(qid=qid, answer=None, contexts=(), model=None, latency_sec=None,
                                  input_tokens=None, output_tokens=None, error="답변 파일에 없음",
                                  missing=True)  # 요약에서 "빠진 답변"으로 따로 센다
    warnings = [f"답변이 없는 문항 {len(missing)}개: {', '.join(missing)}"] if missing else []
    return answers, warnings


# --- 실험 설정 (홍식 님) ---

def load_run_info(path: Path) -> RunInfo:
    """실험 설정을 읽는다. 이름을 정해 둔 5개 필드만 검사하고 나머지는 raw에 그대로 둔다."""
    try:
        raw = json.loads(_read_text(path))
    except json.JSONDecodeError:
        raise EvalInputError(f"{path.name}: JSON 형식 오류") from None
    if not isinstance(raw, dict):
        raise EvalInputError(f"{path.name}: JSON 객체여야 합니다")
    _require(raw, RUN_INFO_REQUIRED, path.name)
    for name in RUN_INFO_REQUIRED:
        _check_kind(raw, name, "글자", path.name, nullable=False)
    if raw["context_mode"] not in CONTEXT_MODES:
        raise EvalInputError(f"{path.name}: context_mode는 gold 또는 retrieved여야 합니다")
    # compare가 이 날짜 순서로 기준 실행을 정하므로, 형식이 섞이면 판정이 조용히 틀린다.
    # 1) 정규식으로 모양을 하나로 정하고(fromisoformat만 쓰면 "2026-12-18"이나 "+09:00"이 붙은 값도 통과한다)
    # 2) fromisoformat으로 13월 같은 없는 날짜를 거른다
    created_at = raw["created_at"]
    try:
        if not CREATED_AT_PATTERN.fullmatch(created_at):
            raise ValueError
        datetime.fromisoformat(created_at)
    except ValueError:
        raise EvalInputError(
            f"{path.name}: created_at은 YYYY-MM-DDTHH:MM:SS 형식이어야 합니다(예: 2026-12-18T10:00:00)") from None
    return RunInfo(raw=raw, **{name: raw[name] for name in RUN_INFO_REQUIRED})


# --- 사람이 고친 값 ---

def load_overrides(path: Path, questions: dict[str, Question]) -> dict[str, Verdict]:
    """사람이 고친 값(overrides.jsonl)을 읽는다. 파일이 없으면 빈 dict.

    "채점 못 함"을 사람이 채우거나, 사람과 채점 모델의 점수가 다를 때 사람 점수를 쓰기 위한 파일이다.
    """
    if not path.exists():
        return {}
    overrides: dict[str, Verdict] = {}
    for n, line in _numbered_lines(path):
        record = _parse_line(path, n, line)
        where = f"{path.name} {n}번째 줄"
        _require(record, OVERRIDE_REQUIRED, where)
        qid = record["qid"]
        if qid not in questions:
            raise EvalInputError(f"{where}: 질문셋에 없는 qid입니다: {qid}")
        if qid in overrides:
            raise EvalInputError(f"{where}: 같은 qid가 두 번 있습니다: {qid}")
        try:
            overrides[qid] = Verdict(
                # 사람이 빠뜨리기 쉬운 값은 기본값을 넣어 준다
                reason=record.get("reason", "사람이 고침"),
                unsupported_claims=record.get("unsupported_claims", []),
                # ask_user 문항을 고칠 때만 적는다
                asked_user=record.get("asked_user", False),
                **{name: record[name] for name in OVERRIDE_REQUIRED if name != "qid"},
            )
        except ValidationError:
            # 예: "faithful": "yes" 처럼 형식이 틀린 값
            raise EvalInputError(f"{where}: 값의 형식이 잘못되었습니다") from None
    return overrides


# --- 채점 결과 ---

def load_judgments(path: Path) -> tuple[dict[str, Judgment], list[str]]:
    """채점 결과를 읽는다. 같은 qid가 여러 줄이면 마지막 줄을 쓴다.

    중간에 멈춰 마지막 줄만 반쯤 쓰였다면 그 줄은 경고와 함께 버린다.
    """
    if not path.exists():
        return {}, []
    # 마지막 줄만 깨짐 = Ctrl+C로 쓰다가 멈춤. 그 줄만 버리면 이어서 채점할 수 있다.
    records, broken = read_appended_jsonl(path)
    judgments: dict[str, Judgment] = {}
    warnings: list[str] = []
    if broken is not None:
        warnings.append(f"{path.name}의 마지막 줄({broken}번째)이 깨져 있어 무시했습니다. 그 문항은 다시 채점합니다.")
    for n, record in records:
        try:
            judgment = Judgment.from_dict(record)
        except (TypeError, ValidationError):
            raise EvalInputError(f"{path.name} {n}번째 줄: 채점 결과의 형식이 잘못되었습니다") from None
        # 같은 qid로 다시 넣으면 값이 바뀌므로 "마지막 줄이 이긴다"가 자동으로 된다
        judgments[judgment.qid] = judgment
    return judgments, warnings


def spent_judge_cost(paths: RunPaths) -> float:
    """이 실행 폴더에서 채점에 쓴 돈 전부(달러).

    load_judgments는 문항마다 마지막 줄만 쓰지만, 앞에서 실패한 시도와 --rescore 백업 파일의 비용도
    실제로 나간 돈이다. 그래서 여기서는 judgments.jsonl과 백업 파일의 모든 줄을 더한다.
    끊긴 줄처럼 읽을 수 없는 줄(한글 중간에서 끊겨 UTF-8로 읽히지 않는 줄 포함)은 건너뛴다.
    """
    files = [paths.judgments, *sorted(paths.dir.glob("judgments.*.bak.jsonl"))]
    total = 0.0
    for path in files:
        if not path.exists():
            continue
        for _, line in _decoded_lines(path):
            if line is None:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and isinstance(record.get("judge_cost_usd"), (int, float)):
                total += record["judge_cost_usd"]
    return total
