"""답변 생성 기법(evaluation/generation/techniques/)을 가짜 모델로 확인한다. API와 Chroma를 부르지 않는다.

예시의 기관, 사업, 숫자는 모두 지어낸 것이다.
"""

from langchain_core.messages import AIMessage

from evaluation.generation.techniques.history import REWRITE_PROMPT, history_messages, rewrite_question
from evaluation.generation.techniques.usage import TokenMeter


class FakeLLM:
    """정한 글을 차례로 돌려주고, 받은 메시지를 calls에 남긴다."""

    def __init__(self, *texts, usage=(10, 2)):
        self.texts = list(texts)
        self.usage = usage   # (입력 토큰, 출력 토큰). None이면 토큰 수를 알려 주지 않는 모델을 흉내 낸다
        self.calls = []

    def invoke(self, messages):
        self.calls.append(messages)
        usage = None
        if self.usage is not None:
            input_tokens, output_tokens = self.usage
            usage = {"input_tokens": input_tokens, "output_tokens": output_tokens, "total_tokens": input_tokens + output_tokens}
        return AIMessage(self.texts.pop(0), usage_metadata=usage)


HISTORY = [
    {"role": "user", "content": "가온시 도서관 사업의 예산은?"},
    {"role": "assistant", "content": "2억 3천만 원입니다."},
]


# 1. 토큰 합계 (usage.py)

def test_meter_adds_every_call():
    meter = TokenMeter(FakeLLM("가", "나"))
    # 아직 부르지 않았으면 0이 아니라 "모름"이다
    assert (meter.input_tokens, meter.output_tokens) == (None, None)

    assert meter.invoke([]).text == "가"   # 응답은 바꾸지 않고 그대로 돌려준다
    meter.invoke([])
    assert (meter.input_tokens, meter.output_tokens) == (20, 4)


def test_meter_is_unknown_when_any_call_has_no_usage():
    # 일부만 더한 숫자를 적으면 실제보다 싸 보인다. 중간에 한 번만 빠져도 끝까지 모름이어야 한다
    llm = FakeLLM("가", "나", "다")
    meter = TokenMeter(llm)
    meter.invoke([])
    llm.usage = None
    meter.invoke([])
    llm.usage = (10, 2)
    meter.invoke([])
    assert (meter.input_tokens, meter.output_tokens) == (None, None)


# 2. 앞 대화 반영 (history.py)

def test_rewrite_sends_history_and_returns_one_line():
    llm = FakeLLM(" 가온시 도서관 사업의\n기간은? ")
    assert rewrite_question(llm, "그럼 기간은?", HISTORY) == "가온시 도서관 사업의 기간은?"
    assert llm.calls == [[
        ("system", REWRITE_PROMPT),
        ("human", "앞 대화:\n사용자: 가온시 도서관 사업의 예산은?\n답변: 2억 3천만 원입니다.\n\n후속 질문:\n그럼 기간은?"),
    ]]


def test_blank_rewrite_is_none():
    assert rewrite_question(FakeLLM("  \n"), "그럼 기간은?", HISTORY) is None


def test_history_becomes_chat_turns():
    assert history_messages(HISTORY) == [("human", "가온시 도서관 사업의 예산은?"), ("ai", "2억 3천만 원입니다.")]
