"""질문셋 읽기와 데이터 형식 테스트."""

import pytest

from evaluation.generation.files import load_questions, question_set_path
from evaluation.generation.schema import EvalInputError, Judgment
from generation_eval_helpers import V1_PATH, make_question, make_verdict

AGENT_V0_PATH = V1_PATH.parents[1] / "agent" / "v0" / "agent_v0_questions_50.json"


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


def test_agent_question_set_loads_without_v1_only_fields():
    # 에이전트 질문셋(AG-V0)에는 answerable, absence_check가 없고 scenario, as_of_date, expected_tools가 있다
    qs = load_questions(AGENT_V0_PATH)
    assert len(qs) == 50
    assert sum(q.must_answer for q in qs.values()) == 40
    assert sum(q.must_refuse for q in qs.values()) == 5
    assert sum(q.must_ask for q in qs.values()) == 5
    q = qs["AG-V0-R-MT-01"]
    assert (q.scenario, q.as_of_date, q.answerable, q.absence_check) == ("R", "2024-05-10", None, None)
    assert set(q.expected_tools) <= {"notices", "retrieve", "clients", "calculate"}
    # 도구 없이 답하는 문항은 빈 tuple, V1처럼 칸이 없는 질문셋은 None
    assert qs["AG-V0-NT-01"].expected_tools == ()
    assert load_questions(V1_PATH)["V1-F-01"].expected_tools is None


def test_unknown_question_set_is_error(tmp_path):
    with pytest.raises(EvalInputError):
        question_set_path(tmp_path, "V9")


def test_v1_question_set_path(tmp_path):
    assert question_set_path(tmp_path, "V1") == tmp_path / "evaluation" / "v1" / "v1_questions_50.json"


def test_v0_question_set_can_be_scored():
    qs = load_questions(question_set_path(V1_PATH.parents[2], "V0"))
    assert len(qs) == 50
    assert all(qid.startswith("V0-") for qid in qs)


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


def test_judgment_written_by_judge_v1_is_read_without_asked_user():
    # judge-v1의 judgments.jsonl에는 asked_user가 없다. 다시 채점하지 않아도 요약할 수 있어야 한다
    j = Judgment(qid="T-F-01", category="simple_fact", expected_behavior="answer", status="scored",
                 verdict=make_verdict(), overridden=False, accuracy=2, success=True, unscored_reason=None,
                 judge_model="gpt-6.1-terra", judge_prompt_version="judge-v1", judge_reasoning_effort="low",
                 judge_input_tokens=10, judge_output_tokens=5, judge_cost_usd=0.001,
                 scored_at="2026-12-19T10:00:00")
    old = j.to_dict()
    del old["verdict"]["asked_user"]
    assert Judgment.from_dict(old).verdict.asked_user is False


# --- 검토 후 추가: 점수가 조용히 틀어지는 질문셋 값 ---

def _write_set(tmp_path, **changes):
    """V1 첫 문항(답해야 하는 문항)을 일부만 바꾼 질문셋 파일."""
    import json

    raw = json.loads(V1_PATH.read_text(encoding="utf-8"))[0]
    raw.update(changes)
    path = tmp_path / "set.json"
    path.write_text(json.dumps([raw], ensure_ascii=False), encoding="utf-8")
    return path


def test_answerable_question_without_key_facts_is_error(tmp_path):
    # key_facts가 비면 아무것도 맞히지 못해도 2점이 되므로 막는다
    with pytest.raises(EvalInputError, match="V1-F-01.*key_facts"):
        load_questions(_write_set(tmp_path, key_facts=[], min_key_facts=None, required_key_facts=[]))


def test_unknown_expected_behavior_is_error(tmp_path):
    # 모르는 값이면 정확성도 거절도 되묻기도 재지 않아 그 문항이 조용히 빠진다
    with pytest.raises(EvalInputError, match="V1-F-01.*expected_behavior"):
        load_questions(_write_set(tmp_path, expected_behavior="ask"))


def test_as_of_date_in_wrong_format_is_error(tmp_path):
    with pytest.raises(EvalInputError, match="V1-F-01.*as_of_date"):
        load_questions(_write_set(tmp_path, as_of_date="2024.05.10"))


def test_ask_user_question_may_have_no_key_facts(tmp_path):
    # 정확성을 재지 않는 문항은 key_facts가 비어도 된다
    path = _write_set(tmp_path, expected_behavior="ask_user", key_facts=[], min_key_facts=None, required_key_facts=[])
    assert load_questions(path)["V1-F-01"].must_ask


@pytest.mark.parametrize("value", [0, 3])
def test_min_key_facts_out_of_range_is_error(tmp_path, value):
    # 0이면 항상 2점, key_facts 개수보다 크면 절대 2점이 안 된다
    path = _write_set(tmp_path, key_facts=["a", "b"], min_key_facts=value, required_key_facts=[])
    with pytest.raises(EvalInputError, match="V1-F-01.*min_key_facts"):
        load_questions(path)


def test_question_set_non_utf8_is_error(tmp_path):
    path = tmp_path / "set.json"
    path.write_bytes('[{"qid": "가"}]'.encode("cp949"))
    with pytest.raises(EvalInputError, match="UTF-8"):
        load_questions(path)
