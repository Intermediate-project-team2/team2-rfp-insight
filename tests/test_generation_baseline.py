import pytest
from unittest.mock import Mock

from evaluation.generation_baseline import (
    create_run_dir,
    select_questions,
    get_question_set_version,
    evaluate_question,
)


# 1. 실험 경로 검증

@pytest.mark.parametrize("run_id", ["../test", "/tmp/test", ""])
def test_invalid_run_id(tmp_path, run_id):
    with pytest.raises(ValueError):
        create_run_dir(tmp_path, run_id)


def test_duplicate_run_id(tmp_path):
    create_run_dir(tmp_path, "test-001")

    with pytest.raises(FileExistsError):
        create_run_dir(tmp_path, "test-001")


# 2. 질문 선택 및 버전 검증

def test_select_questions_by_category():
    questions = [
        {"qid": "A-01", "category": "A"},
        {"qid": "A-02", "category": "A"},
        {"qid": "B-01", "category": "B"},
        {"qid": "B-02", "category": "B"},
    ]

    selected = select_questions(questions, limit=2)

    assert [q["qid"] for q in selected] == ["A-01", "B-01"]


@pytest.mark.parametrize("version", ["V0", "V1", "V2"])
def test_question_set_version(version):
    questions = [{"version": version}]

    assert get_question_set_version(questions) == version


def test_mixed_question_set_versions():
    questions = [
        {"version": "V0"},
        {"version": "V1"},
    ]

    with pytest.raises(ValueError):
        get_question_set_version(questions)


# 3. 답변 생성 및 오류 처리 검증

def test_evaluate_question_success():
    retriever = Mock()
    retriever.invoke.return_value = []

    llm = Mock()
    llm.invoke.return_value.text = "테스트 답변"
    llm.invoke.return_value.usage_metadata = {
        "input_tokens": 100,
        "output_tokens": 20,
    }

    result = evaluate_question(
        llm,
        retriever,
        {"qid": "TEST-01", "question": "테스트 질문"},
        "test-model",
    )

    assert result["qid"] == "TEST-01"
    assert result["answer"] == "테스트 답변"
    assert result["input_tokens"] == 100
    assert result["output_tokens"] == 20
    assert result["error"] is None
    assert result["latency_sec"] >= 0


def test_evaluate_question_error():
    retriever = Mock()
    retriever.invoke.side_effect = ValueError("검색 오류")

    llm = Mock()

    result = evaluate_question(
        llm,
        retriever,
        {"qid": "TEST-01", "question": "테스트 질문"},
        "test-model",
    )

    assert result["answer"] is None
    assert result["error"] == "ValueError"

    llm.invoke.assert_not_called()