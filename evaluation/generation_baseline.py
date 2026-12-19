import json
from pathlib import Path


# 프로젝트 루트 및 평가 질문 세트 경로
PROJECT_ROOT = Path(__file__).resolve().parents[1]

QUESTION_SET_PATH = (
    PROJECT_ROOT / "data" / "evaluation" / "v1" / "v1_questions_50.json"
)


def load_questions(path: Path = QUESTION_SET_PATH) -> list[dict]:
    """평가 질문 세트 JSON 파일을 불러온다."""
    with path.open("r", encoding="utf-8") as file:
        questions = json.load(file)

    return questions


if __name__ == "__main__":
    questions = load_questions()

    print(f"전체 질문 수: {len(questions)}")
    print("첫 번째 질문 ID:", questions[0]["qid"])
    print("첫 번째 질문:", questions[0]["question"])
