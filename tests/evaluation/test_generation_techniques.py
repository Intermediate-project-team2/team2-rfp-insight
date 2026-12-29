"""답변 생성 기법(evaluation/generation/techniques/)을 가짜 모델로 확인한다. API와 Chroma를 부르지 않는다.

예시의 기관, 사업, 숫자는 모두 지어낸 것이다.
"""

from types import SimpleNamespace

from langchain_core.messages import AIMessage

from evaluation.generation import baseline
from evaluation.generation.techniques.compose import build_system_prompt, prompt_record
from evaluation.generation.techniques.history import REWRITE_PROMPT, history_messages, rewrite_question
from evaluation.generation.techniques.usage import TokenMeter
from src.config import GenerationConfig
from src.retrieval.contract import RetrievedChunk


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


# 3. 베이스라인과 연결 (compose.py, baseline.py)

CONTEXTS = [
    {"chunk_id": "C1", "doc_id": "R901", "text": "[R901 | 가온시 | 도서관 | p.5]\n기간은 8개월이다."},
    {"chunk_id": "C2", "doc_id": "R902", "text": "[R902 | 나래공사 | 홈페이지 | p.1]\n기간은 3개월이다."},
]
FOLLOW_UP = {"qid": "V0-C-01", "question": "그럼 기간은?", "history": HISTORY}
FIRST_QUESTION = {"qid": "V0-F-01", "question": "그럼 기간은?", "history": []}
# FakeRetriever가 찾은 청크 하나로 만든 마지막 메시지. 기법을 켜기 전의 baseline.py가 보내던 글이다
LAST_MESSAGE = ("human", "참고 문서:\n[R901 | 가온시 | 도서관 | p.5]\n기간은 8개월이다.\n\n질문:\n그럼 기간은?")


class FakeRetriever:
    """무엇을 묻든 같은 청크 하나를 찾고, 받은 검색어를 queries에 남긴다."""

    def __init__(self):
        self.queries = []

    async def retrieve(self, query, top_k):
        self.queries.append(query)
        return [RetrievedChunk(chunk_id="C1", doc_id="R901", text="기간은 8개월이다.", page_start=5, page_end=5, score=0.9)]


DOCUMENTS = {"R901": {"agency": "가온시", "title": "도서관"}}


def ask(llm, item, **switches):
    """기법을 켜고 문항 하나에 답한다. (answers.jsonl의 한 줄, 검색어 목록)을 돌려준다."""
    retriever = FakeRetriever()
    row = baseline.evaluate_question(llm, retriever, item, "test-model", 4, DOCUMENTS, GenerationConfig(**switches))
    return row, retriever.queries


def test_all_off_sends_the_baseline_request():
    llm = FakeLLM("답")
    baseline.generate_answer(llm, "기간은?", CONTEXTS)
    assert llm.calls == [[
        ("system", baseline.SYSTEM_PROMPT),
        ("human", "참고 문서:\n[R901 | 가온시 | 도서관 | p.5]\n기간은 8개월이다.\n\n"
                  "[R902 | 나래공사 | 홈페이지 | p.1]\n기간은 3개월이다.\n\n질문:\n기간은?"),
    ]]
    assert build_system_prompt(baseline.SYSTEM_PROMPT, GenerationConfig()) == baseline.SYSTEM_PROMPT


def test_prompt_record():
    # 끄면 지금까지의 prompt.txt와 같아야 예전 실험과 비교할 수 있다
    base = baseline.SYSTEM_PROMPT
    assert prompt_record(base, GenerationConfig()) == base
    # 켜면 따로 보내는 지시문도 남는다
    assert prompt_record(base, GenerationConfig(history=True)) == (
        f"{base}\n=== 질문 다시 쓰기 (history) ===\n{REWRITE_PROMPT}")


def test_history_off_ignores_dialogue():
    llm = FakeLLM("답")
    row, queries = ask(llm, FOLLOW_UP)
    assert queries == ["그럼 기간은?"]
    assert llm.calls == [[("system", baseline.SYSTEM_PROMPT), LAST_MESSAGE]]
    assert "technique" not in row


def test_history_rewrites_search_and_keeps_original_question():
    llm = FakeLLM("가온시 도서관 사업의 기간은?", "8개월입니다.")
    row, queries = ask(llm, FOLLOW_UP, history=True)
    assert queries == ["가온시 도서관 사업의 기간은?"]   # 검색에는 다시 쓴 질문
    # 답변 생성에는 앞 대화와 원래 질문. 시스템 프롬프트는 그대로다
    assert llm.calls[1] == [("system", baseline.SYSTEM_PROMPT), *history_messages(HISTORY), LAST_MESSAGE]
    assert row["answer"] == "8개월입니다."
    assert (row["input_tokens"], row["output_tokens"]) == (20, 4)   # 두 번 부른 합계
    assert row["technique"] == {"search_query": "가온시 도서관 사업의 기간은?"}


def test_history_leaves_other_questions_unchanged():
    # 앞 대화가 없는 문항은 켜도 요청이 같아야, 점수 차이를 후속 질문에서만 보면 된다
    llm = FakeLLM("답")
    row, queries = ask(llm, FIRST_QUESTION, history=True)
    assert queries == ["그럼 기간은?"]
    assert llm.calls == [[("system", baseline.SYSTEM_PROMPT), LAST_MESSAGE]]
    assert "technique" not in row


def test_empty_rewrite_searches_the_original_question():
    llm = FakeLLM(" ", "8개월입니다.")
    row, queries = ask(llm, FOLLOW_UP, history=True)
    assert queries == ["그럼 기간은?"]
    assert llm.calls[1] == [("system", baseline.SYSTEM_PROMPT), *history_messages(HISTORY), LAST_MESSAGE]
    assert row["technique"] == {"fallback": ["history"]}


def test_failed_rewrite_is_an_error():
    # 조용히 원래 질문으로 넘어가면 기법을 켠 실험에 베이스라인 답변이 섞인다
    class BrokenLLM:
        def invoke(self, messages):
            raise TimeoutError

    row, queries = ask(BrokenLLM(), FOLLOW_UP, history=True)
    assert (row["answer"], row["error"], queries) == (None, "TimeoutError", [])


def test_question_without_text_is_recorded_as_an_error():
    # 잘못된 문항 하나 때문에 나머지 문항의 실행까지 멈추면 안 된다
    row, _ = ask(FakeLLM(), {"qid": "V0-F-01"})
    assert (row["answer"], row["error"]) == (None, "KeyError")


def run_all(llm, tmp_path, **switches):
    settings = SimpleNamespace(llm=SimpleNamespace(model="test-model"), retrieval=SimpleNamespace(top_k=4),
                               generation=GenerationConfig(**switches))
    baseline.run_evaluation(llm, FakeRetriever(), [FIRST_QUESTION, FOLLOW_UP], settings, tmp_path, DOCUMENTS)


def test_run_evaluation_reports_fallback(tmp_path, capsys):
    run_all(FakeLLM("답", " ", "답"), tmp_path, history=True)
    assert "기법을 적용하지 못한 문항: V0-C-01(history)" in capsys.readouterr().out


def test_run_evaluation_says_nothing_without_fallback(tmp_path, capsys):
    run_all(FakeLLM("답", "다시 쓴 질문", "답"), tmp_path, history=True)
    assert "적용하지 못한" not in capsys.readouterr().out
