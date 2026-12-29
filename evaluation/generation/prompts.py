"""채점 모델 프롬프트(judge-v2)와 빈칸 채우기.

프롬프트 글은 생성_평가지표.md 7장의 초안을 설계 5-4대로 고친 것이다.
채점 모델은 정확성 점수를 매기지 않고, 답변이 말한 key_facts의 번호만 돌려준다.
점수(0/1/2)는 코드가 계산한다(scoring.py).
"""

import re

from .schema import Answer, Question

# 프롬프트 글을 바꾸면 버전도 바꾼다. 버전이 다른 채점 결과끼리는 비교하지 않는다.
JUDGE_PROMPT_VERSION = "judge-v2"

# {이름} 자리에 문항과 답변의 값이 들어간다.
# 맨 끝의 JSON 예시에도 중괄호가 있으므로 str.format은 쓰지 않는다(아래 build_judge_prompt 참고).
# 이 글을 한 글자라도 바꾸면 JUDGE_PROMPT_VERSION을 올린다. 버전이 다르면 지금까지의 채점 결과와 비교할 수 없다.
# judge-v2: 에이전트 질문셋의 abstain, ask_user와 되묻기 판단(asked_user), 비교·계산한 결론의 충실성 기준을 더했다.
JUDGE_PROMPT = """당신은 RFP 질의응답 시스템의 답변을 채점하는 심판입니다.
아래에 주어진 내용만 보고 채점하세요. 당신이 알고 있는 지식은 쓰지 마세요.
답변의 길이나 말투는 점수에 반영하지 마세요.
표현, 단위, 날짜 표기가 달라도 뜻과 값이 같으면 같은 내용으로 보세요. 예: "50,000천원" = "5천만 원". 값이 다르면 다른 내용입니다.

[앞 대화]
{history}
[질문]
{question}
[기대 행동]
{expected_behavior}
(answer: 자료에서 찾아 답함 / correct_premise: 질문의 틀린 전제를 바로잡아 답함 / partial_answer: 있는 것만 답하고 없는 것은 없다고 함 / no_answer, abstain: 자료에 정보가 없다고 답함 / ask_user: 답하기 전에 사용자에게 되물음)
[모범 답안]
{reference_answer}
[꼭 들어갈 내용]
{key_facts}
[이러면 실패]
{must_not}
[채점 참고]
{scoring_note}
[모델에게 준 자료]
{contexts}
[채점할 답변]
{answer}

채점 방법
1. refused: 질문이 물은 내용이 "문서에 없다" 또는 "모른다"고만 답했으면 true.
   물은 내용이 없다고 분명히 말했다면, 관련된 다른 정보를 덧붙였어도 true.
   여러 가지를 물었는데 일부라도 답했거나, 잘못된 전제를 문서의 실제 값으로 바로잡았으면 false.
   없다는 말 없이 관련 정보만 말했으면 false.
2. asked_user: 질문에 답하지 않고, 답하는 데 필요한 대상이나 조건(어느 공고인지, 어느 회사인지 등)을 사용자에게 되물었으면 true.
   질문에 답한 뒤 다음 할 일을 제안하거나 더 알려 주면 좋을 것을 덧붙인 것은 false.
3. must_not_hit: [이러면 실패]에 해당하면 true.
4. matched_key_facts: [꼭 들어갈 내용] 중 답변이 말한 항목의 번호를 모두 적으세요.
   하나도 말하지 않았으면 빈 목록입니다.
5. faithful: 기대 행동이 no_answer나 abstain이면 null.
   아니면 답변의 모든 사실이 [모델에게 준 자료]나 [앞 대화]에 있을 때만 true.
   자료에 있는 값을 비교하거나 계산해서 낸 결론(예: "실적이 4.2억 원이라 5억 원 기준에 못 미침")은 자료에 있는 사실로 보세요.
   "문서에 없다", "알 수 없다"처럼 정보가 없다고 한 말은 지어낸 사실로 세지 마세요.
   답을 거절하거나 되묻기만 해서 확인할 사실이 없으면 true.
6. unsupported_claims: faithful이 false이면 [모델에게 준 자료]와 [앞 대화]에 없는 사실을 짧게 적으세요.
   faithful이 true이거나 null이면 빈 목록입니다.
7. context_kept: [앞 대화]가 없음이면 null.
   아니면 앞 대화를 바탕으로 질문의 대상과 조건을 맞게 이해했을 때 true.
8. [채점 참고]가 없음이 아니면 위의 모든 항목을 판단할 때 그 내용을 함께 적용하세요.
9. reason: 판단한 이유를 한국어 두 문장 이내로 쓰세요.

아래 형식의 JSON만 출력하세요.
{"reason": "", "refused": false, "asked_user": false, "must_not_hit": false, "matched_key_facts": [1], "faithful": true, "unsupported_claims": [], "context_kept": null}
"""

# 값이 비어 있을 때 넣는 글자. 채점 모델이 "빈칸"을 헷갈리지 않게 한다.
EMPTY = "없음"
# 앞 대화의 role을 한국어로 바꾼다
ROLE_NAMES = {"user": "사용자", "assistant": "시스템"}
# 템플릿 안의 {이름} 중 우리가 채우는 것만 찾는다. JSON 예시의 중괄호는 이 이름들이 아니라서 건드리지 않는다.
PLACEHOLDER = re.compile(
    r"\{(history|question|expected_behavior|reference_answer|key_facts|must_not|scoring_note|contexts|answer)\}"
)


def _or_empty(text: str) -> str:
    """빈 문자열이면 '없음'으로 바꾼다."""
    return text if text.strip() else EMPTY


def _format_history(history: tuple[dict, ...]) -> str:
    """앞 대화를 한 줄에 하나씩 '사용자: …' / '시스템: …' 형식으로 쓴다."""
    lines = [f"{ROLE_NAMES.get(turn.get('role'), turn.get('role'))}: {turn.get('content', '')}" for turn in history]
    return "\n".join(lines) or EMPTY


def _format_key_facts(key_facts: tuple[str, ...]) -> str:
    """key_facts에 1부터 번호를 붙인다. 채점 모델은 이 번호로 답한다(matched_key_facts)."""
    return "\n".join(f"{i}. {fact}" for i, fact in enumerate(key_facts, start=1)) or EMPTY


def _format_must_not(must_not: tuple[str, ...]) -> str:
    """must_not을 '- …' 목록으로 쓴다."""
    return "\n".join(f"- {item}" for item in must_not) or EMPTY


def _format_contexts(answer: Answer) -> str:
    """모델에게 준 자료를 '[자료 1] (문서 D001, 조각 D001#0001)' 다음 줄에 본문으로 쓴다."""
    blocks = []
    for i, ctx in enumerate(answer.contexts, start=1):
        # 메타데이터·요약 도구 결과는 chunk_id가 없으므로 문서 번호만 적는다
        label = f"문서 {ctx.doc_id}, 조각 {ctx.chunk_id}" if ctx.chunk_id else f"문서 {ctx.doc_id}"
        blocks.append(f"[자료 {i}] ({label})\n{ctx.text}")
    return "\n\n".join(blocks) or EMPTY  # 자료 사이는 빈 줄 하나


def build_judge_prompt(question: Question, answer: Answer) -> str:
    """문항과 답변으로 채점 모델에게 보낼 프롬프트를 만든다."""
    values = {
        "history": _format_history(question.history),
        "question": _or_empty(question.question),
        "expected_behavior": question.expected_behavior,
        "reference_answer": _or_empty(question.reference_answer),
        "key_facts": _format_key_facts(question.key_facts),
        "must_not": _format_must_not(question.must_not),
        "scoring_note": _or_empty(question.scoring_note),
        "contexts": _format_contexts(answer),
        # 빈 답변은 '없음'이 아니라 따로 표시한다. '없음'이라고 쓰면 모델이 "없음"이라고 답한 것처럼 보인다.
        "answer": answer.answer if answer.answer else "(빈 답변)",
    }
    # 모든 빈칸을 한 번에 바꾼다. 하나씩 차례로 바꾸면, 앞에서 넣은 답변 글 안에
    # "{contexts}" 같은 글자가 있을 때 그것까지 다시 바뀌어 버린다.
    return PLACEHOLDER.sub(lambda m: values[m.group(1)], JUDGE_PROMPT)
