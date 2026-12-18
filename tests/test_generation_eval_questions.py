"""질문셋 읽기와 데이터 형식 테스트."""

import pytest

from evaluation.generation.files import load_questions, question_set_path
from evaluation.generation.schema import EvalInputError, Judgment
from generation_eval_helpers import V1_PATH, make_question, make_verdict


def test_v1_loads_50_questions_in_file_order():
    qs = load_questions(V1_PATH)
    assert len(qs) == 50
    assert list(qs)[0] == "V1-F-01"


def test_needed_key_facts_uses_min_or_all():
    qs = load_questions(V1_PATH)
    assert qs["V1-C-01"].needed_key_facts == 4
    assert qs["V1-C-02"].needed_key_facts == 4
    q = make_question(key_facts=("a", "b", "c"), min_key_facts=None)
    assert q.needed_key_facts == 3


def test_required_indices_map_to_key_fact_numbers():
    q = make_question(key_facts=("a", "b", "c"), required_key_facts=("c",))
    assert q.required_indices == (3,)


def test_required_key_fact_not_in_key_facts_is_error():
    with pytest.raises(EvalInputError):
        make_question(key_facts=("a",), required_key_facts=("z",)).required_indices


def test_v1_counts_by_behavior():
    qs = load_questions(V1_PATH).values()
    assert sum(q.must_answer for q in qs) == 42
    assert sum(q.expected_behavior == "no_answer" for q in qs) == 8
    assert sum(q.category == "follow_up" for q in qs) == 10


def test_unknown_question_set_is_error(tmp_path):
    with pytest.raises(EvalInputError):
        question_set_path(tmp_path, "V9")


def test_v1_question_set_path(tmp_path):
    assert question_set_path(tmp_path, "V1") == tmp_path / "evaluation" / "v1" / "v1_questions_50.json"


def test_duplicate_qid_in_question_set_is_error(tmp_path):
    import json

    raw = json.loads(V1_PATH.read_text(encoding="utf-8"))
    path = tmp_path / "dup.json"
    path.write_text(json.dumps([raw[0], raw[0]], ensure_ascii=False), encoding="utf-8")
    with pytest.raises(EvalInputError):
        load_questions(path)


def test_judgment_round_trip():
    j = Judgment(qid="T-F-01", category="simple_fact", expected_behavior="answer", status="scored",
                 verdict=make_verdict(), overridden=False, accuracy=2, success=True, unscored_reason=None,
                 judge_model="gpt-6.1-terra", judge_prompt_version="judge-v1", judge_reasoning_effort="low",
                 judge_input_tokens=10, judge_output_tokens=5, judge_cost_usd=0.001,
                 scored_at="2026-12-19T10:00:00")
    assert Judgment.from_dict(j.to_dict()) == j
