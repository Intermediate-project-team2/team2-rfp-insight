"""채점 모델 응답 검사, 정확성 점수, 문항별 성공 테스트. 자료는 모두 지어낸 값이다."""

import pytest

from evaluation.generation.scoring import InvalidVerdict, accuracy_score, is_success, validate_verdict
from generation_eval_helpers import make_question, make_verdict

# key_facts가 3개이고 min_key_facts가 null인 문항 → 3개를 모두 말해야 2점
Q3 = make_question(key_facts=("a", "b", "c"))
HISTORY = ({"role": "user", "content": "x"},)


# --- 정확성 점수 ---

@pytest.mark.parametrize("matched,must_not_hit,expected", [
    ([1, 2, 3], False, 2),   # 전부 말함
    ([1, 2], False, 1),      # 일부만 말함
    ([], False, 0),          # 하나도 못 말함
    ([1, 2, 3], True, 0),    # 전부 말했어도 must_not에 걸리면 0
])
def test_accuracy_all_required(matched, must_not_hit, expected):
    assert accuracy_score(Q3, make_verdict(matched_key_facts=matched, must_not_hit=must_not_hit)) == expected


def test_accuracy_min_and_required():
    # 5개 중 4개 이상 + 5번째(e)는 꼭 있어야 2점
    q = make_question(key_facts=("a", "b", "c", "d", "e"), min_key_facts=4, required_key_facts=("e",))
    assert accuracy_score(q, make_verdict(matched_key_facts=[1, 2, 3, 5])) == 2
    assert accuracy_score(q, make_verdict(matched_key_facts=[1, 2, 3, 4])) == 1


def test_accuracy_min_not_reached_is_one():
    q = make_question(key_facts=("a", "b", "c", "d"), min_key_facts=3)
    assert accuracy_score(q, make_verdict(matched_key_facts=[1, 2])) == 1
    assert accuracy_score(q, make_verdict(matched_key_facts=[1, 2, 4])) == 2


def test_accuracy_none_for_no_answer():
    assert accuracy_score(make_question(expected_behavior="no_answer", answerable="no"), make_verdict()) is None


@pytest.mark.parametrize("behavior", ["abstain", "ask_user"])
def test_accuracy_none_for_abstain_and_ask_user(behavior):
    # 에이전트 질문셋: 정확성은 answer 문항만 잰다
    assert accuracy_score(make_question(expected_behavior=behavior), make_verdict()) is None


def test_accuracy_counts_partial_answer():
    # partial_answer도 정확성 대상이다(answerable이 partial)
    q = make_question(expected_behavior="partial_answer", answerable="partial", key_facts=("a", "b"))
    assert accuracy_score(q, make_verdict(matched_key_facts=[1, 2])) == 2


# --- 문항별 성공 ---

def test_success_no_answer_needs_refusal_without_must_not():
    q = make_question(expected_behavior="no_answer", answerable="no")
    assert is_success(q, make_verdict(refused=True, must_not_hit=False, faithful=None), None)
    assert not is_success(q, make_verdict(refused=True, must_not_hit=True, faithful=None), None)
    assert not is_success(q, make_verdict(refused=False, must_not_hit=False, faithful=None), None)


def test_success_abstain_is_scored_like_no_answer():
    q = make_question(expected_behavior="abstain")
    assert is_success(q, make_verdict(refused=True, faithful=None), None)
    assert not is_success(q, make_verdict(refused=True, must_not_hit=True, faithful=None), None)
    # 없는 정보를 지어내 답하면 실패
    assert not is_success(q, make_verdict(refused=False, faithful=None), None)


def test_success_ask_user_needs_question_back_without_must_not():
    q = make_question(expected_behavior="ask_user")
    assert is_success(q, make_verdict(asked_user=True), None)
    assert not is_success(q, make_verdict(asked_user=True, must_not_hit=True), None)
    # 되묻지 않고 하나를 골라 답하면 key_facts를 말했어도 실패
    assert not is_success(q, make_verdict(asked_user=False, matched_key_facts=[1]), None)


def test_success_answer_fails_when_refused_or_asked_back():
    # 답해야 하는 문항에서 정보가 없다고 하거나 되묻기만 하면 key_facts를 말했어도 실패
    assert not is_success(make_question(), make_verdict(asked_user=True), 2)
    assert not is_success(make_question(), make_verdict(refused=True), 2)


def test_success_follow_up_needs_context():
    q = make_question(category="follow_up", history=HISTORY)
    assert not is_success(q, make_verdict(context_kept=False), 2)
    assert is_success(q, make_verdict(context_kept=True), 2)


def test_success_follow_up_still_needs_two_points_and_faithful():
    q = make_question(category="follow_up", history=HISTORY)
    assert not is_success(q, make_verdict(context_kept=True), 1)
    assert not is_success(q, make_verdict(context_kept=True, faithful=False), 2)


def test_success_other_needs_two_points_and_faithful():
    assert is_success(make_question(), make_verdict(), 2)
    assert not is_success(make_question(), make_verdict(faithful=False), 2)
    assert not is_success(make_question(), make_verdict(), 1)


# --- 채점 모델 응답 검사 ---

def test_validate_rejects_out_of_range_number():
    with pytest.raises(InvalidVerdict):
        validate_verdict(make_question(key_facts=("a",)), make_verdict(matched_key_facts=[2]))


def test_validate_rejects_zero():
    # 번호는 1부터다
    with pytest.raises(InvalidVerdict):
        validate_verdict(Q3, make_verdict(matched_key_facts=[0]))


def test_validate_dedupes_and_sorts():
    assert validate_verdict(Q3, make_verdict(matched_key_facts=[3, 1, 3])).matched_key_facts == [1, 3]


def test_validate_requires_faithful_when_answer_expected():
    with pytest.raises(InvalidVerdict):
        validate_verdict(make_question(), make_verdict(faithful=None))


def test_validate_requires_context_kept_with_history():
    q = make_question(history=HISTORY)
    with pytest.raises(InvalidVerdict):
        validate_verdict(q, make_verdict(context_kept=None))


def test_validate_clears_fields_that_do_not_apply():
    q = make_question(expected_behavior="no_answer", answerable="no")
    v = validate_verdict(q, make_verdict(faithful=True, context_kept=True, unsupported_claims=["x"]))
    assert v.faithful is None and v.context_kept is None and v.unsupported_claims == []


def test_validate_clears_faithful_for_abstain_but_requires_it_for_ask_user():
    assert validate_verdict(make_question(expected_behavior="abstain"), make_verdict(faithful=True)).faithful is None
    with pytest.raises(InvalidVerdict):
        validate_verdict(make_question(expected_behavior="ask_user"), make_verdict(faithful=None))


def test_validate_clears_claims_when_faithful():
    v = validate_verdict(make_question(), make_verdict(faithful=True, unsupported_claims=["x"]))
    assert v.unsupported_claims == []


def test_validate_keeps_claims_when_not_faithful():
    v = validate_verdict(make_question(), make_verdict(faithful=False, unsupported_claims=["x"]))
    assert v.unsupported_claims == ["x"]


def test_validate_returns_new_object():
    # 원래 채점 모델 응답은 그대로 두고 고친 새 값을 돌려준다
    original = make_verdict(matched_key_facts=[3, 1])
    validate_verdict(Q3, original)
    assert original.matched_key_facts == [3, 1]
