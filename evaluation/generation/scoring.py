"""채점 모델 응답 검사, 정확성 점수, 문항별 성공.

채점 모델은 "답변이 key_facts의 몇 번을 말했는지"만 알려 준다.
점수와 성공 여부는 여기서 정해진 규칙으로 계산한다(설계 5-6, 생성_평가지표.md 4장).
같은 채점 모델 응답이면 언제 계산해도 같은 점수가 나온다.
"""

from .schema import Question, Verdict


class InvalidVerdict(ValueError):
    """채점 모델 응답이 문항과 맞지 않음. 예: key_facts가 3개인데 4번이라고 답함.

    이 오류가 나면 그 문항을 다시 채점한다(Task 6·7).
    """


def validate_verdict(question: Question, verdict: Verdict) -> Verdict:
    """채점 모델 응답을 검사하고, 정리한 새 Verdict를 돌려준다(원래 값은 바꾸지 않는다)."""
    # 1) 번호 검사: 1부터 key_facts 개수까지만 올 수 있다
    count = len(question.key_facts)
    for number in verdict.matched_key_facts:
        if not 1 <= number <= count:
            raise InvalidVerdict(f"{question.qid}: matched_key_facts에 없는 번호가 있습니다({number}, 전체 {count}개)")
    # 같은 번호가 두 번 오면 하나로, 순서는 작은 번호부터 (set: 중복 없는 모음)
    matched = sorted(set(verdict.matched_key_facts))

    # 2) 충실성: 정보가 없다고 답해야 하는 문항(no_answer, abstain)은 판단하지 않으므로 None. 그 밖에는 꼭 true/false가 있어야 한다
    faithful = verdict.faithful
    if question.must_refuse:
        faithful = None
    elif faithful is None:
        raise InvalidVerdict(f"{question.qid}: faithful이 비어 있습니다")

    # 3) 맥락 유지: 앞 대화가 있을 때만 판단한다
    context_kept = verdict.context_kept
    if not question.history:
        context_kept = None
    elif context_kept is None:
        raise InvalidVerdict(f"{question.qid}: 앞 대화가 있는데 context_kept가 비어 있습니다")

    # 4) 근거 없는 내용 목록은 충실성에 실패했을 때만 남긴다
    claims = list(verdict.unsupported_claims) if faithful is False else []

    # model_copy(update=...): 일부 값만 바꾼 복사본을 만든다(pydantic 기능)
    return verdict.model_copy(update={
        "matched_key_facts": matched,
        "faithful": faithful,
        "context_kept": context_kept,
        "unsupported_claims": claims,
    })


def accuracy_score(question: Question, verdict: Verdict) -> int | None:
    """정확성 점수 0/1/2. 답해야 하는 문항이 아니면(no_answer, abstain, ask_user) 정확성을 재지 않으므로 None."""
    if not question.must_answer:
        return None
    if verdict.must_not_hit:
        return 0  # 틀린 내용을 말하면 다른 것을 맞혀도 0점
    matched = set(verdict.matched_key_facts)
    enough = len(matched) >= question.needed_key_facts
    # issubset: required 번호가 모두 matched 안에 있는지
    has_required = set(question.required_indices).issubset(matched)
    if enough and has_required:
        return 2
    if matched:
        return 1  # 하나라도 맞혔으면 부분 점수
    return 0


def is_success(question: Question, verdict: Verdict, accuracy: int | None) -> bool:
    """문항별 성공 여부.

    | 문항               | 성공 조건                                              |
    | no_answer, abstain | 거절했고(refused) must_not에 안 걸림                     |
    | ask_user           | 되물었고(asked_user) must_not에 안 걸림                  |
    | follow_up          | 정확성 2 + 충실함 + 거절하거나 되묻지 않음 + 앞 대화를 이어받음 |
    | 나머지             | 정확성 2 + 충실함 + 거절하거나 되묻지 않음                    |
    """
    if question.must_refuse:
        return verdict.refused and not verdict.must_not_hit
    if question.must_ask:
        return verdict.asked_user and not verdict.must_not_hit
    # "is True"로 쓰는 이유: None(판단 안 함)을 성공으로 세지 않기 위해
    answered_well = accuracy == 2 and verdict.faithful is True and not verdict.refused and not verdict.asked_user
    if question.category == "follow_up":
        return answered_well and verdict.context_kept is True
    return answered_well
