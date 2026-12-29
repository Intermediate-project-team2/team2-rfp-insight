"""한 문항에 답하는 동안 부른 LLM의 토큰 수를 모두 더한다.

질문 다시 쓰기처럼 LLM을 더 부르는 기법은 답변 생성의 토큰만 적으면 실제보다 싸 보인다.
answers.jsonl의 토큰 수는 모든 호출의 합이어야 한다(evaluation/generation/README.md 2장).
"""


class TokenMeter:
    """LLM을 감싸 토큰 수를 센다. LLM과 똑같이 invoke로 부르므로 기법 코드는 토큰을 신경 쓰지 않아도 된다."""

    def __init__(self, llm):
        self._llm = llm
        self._calls = []   # 호출마다 (입력 토큰, 출력 토큰)

    def invoke(self, messages):
        response = self._llm.invoke(messages)
        usage = response.usage_metadata or {}
        self._calls.append((usage.get("input_tokens"), usage.get("output_tokens")))
        return response

    @property
    def input_tokens(self) -> int | None:
        return self._total(0)

    @property
    def output_tokens(self) -> int | None:
        return self._total(1)

    def _total(self, index: int) -> int | None:
        """부른 적이 없거나 토큰 수를 모르는 호출이 하나라도 있으면 None. 일부만 더하면 틀린 숫자가 맞는 것처럼 보인다."""
        counts = [call[index] for call in self._calls]
        if not counts or None in counts:
            return None
        return sum(counts)
