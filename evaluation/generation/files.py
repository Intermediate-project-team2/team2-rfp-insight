"""생성 평가의 파일 읽기·쓰기와 검사."""

import json
from pathlib import Path

from .schema import EvalInputError, Question

# 질문셋 버전 → data 폴더 안의 위치
QUESTION_SET_FILES = {"V1": ("evaluation", "v1", "v1_questions_50.json")}


def question_set_path(data_dir: Path, question_set: str) -> Path:
    """run_info.json의 question_set 값으로 질문셋 파일 위치를 찾는다."""
    if question_set not in QUESTION_SET_FILES:
        raise EvalInputError(f"모르는 질문셋 버전입니다: {question_set}")
    return data_dir.joinpath(*QUESTION_SET_FILES[question_set])


def load_questions(path: Path) -> dict[str, Question]:
    """질문셋 JSON을 읽어 qid → Question으로 돌려준다(파일 순서 유지)."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except OSError:
        raise EvalInputError(f"질문셋 파일을 읽을 수 없습니다: {path.name}") from None
    except json.JSONDecodeError:
        raise EvalInputError(f"질문셋 파일의 JSON 형식이 잘못되었습니다: {path.name}") from None
    if not isinstance(raw, list):
        raise EvalInputError(f"질문셋 파일은 문항 리스트여야 합니다: {path.name}")

    questions: dict[str, Question] = {}
    for item in raw:
        question = Question.from_dict(item)
        if question.qid in questions:
            raise EvalInputError(f"질문셋에 같은 qid가 두 번 있습니다: {question.qid}")
        question.required_indices  # 대응하지 않는 required_key_facts를 미리 잡는다
        questions[question.qid] = question
    return questions
