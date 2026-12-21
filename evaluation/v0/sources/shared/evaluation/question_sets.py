"""평가용 데이터셋 선택, 실행 ID, 입력 대화의 공통 계약."""

from pathlib import Path
import re


QUESTION_SETS = ("V0", "V1")
V0_SOURCE_QID = re.compile(r"V[01]-([FSMNC])-(0[1-9]|10)")


def question_set_path(data_dir: Path, question_set: str) -> Path:
    if question_set not in QUESTION_SETS:
        raise ValueError(f"모르는 질문셋 버전입니다: {question_set}")
    version = question_set.lower()
    return data_dir / "evaluation" / version / f"{version}_questions_50.json"


def runtime_qid(question_set: str, qid: str) -> str:
    """V0 ID를 그대로 사용하고 이전 V0 파일의 ID도 읽는다."""
    if question_set == "V1":
        return qid
    if question_set != "V0":
        raise ValueError(f"모르는 질문셋 버전입니다: {question_set}")
    match = V0_SOURCE_QID.fullmatch(qid) if isinstance(qid, str) else None
    if match is None:
        raise ValueError(f"유효하지 않은 V0 원본 qid: {qid}")
    return f"V0-{match[1]}-{match[2]}"


def search_query(question: str, history: list[dict[str, str]]) -> str:
    if not history:
        return question
    roles = {"user": "사용자", "assistant": "답변"}
    conversation = "\n".join(f"{roles[turn['role']]}: {turn['content']}" for turn in history)
    return f"{conversation}\n후속 질문: {question}"
