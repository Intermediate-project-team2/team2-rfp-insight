"""정해진 응답을 순서대로 내는 가짜 LLM. 자동 테스트는 실제 LLM을 부르지 않는다."""

from itertools import count
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

_call_ids = count(1)


class ScriptedChatModel(BaseChatModel):
    """responses를 앞에서부터 하나씩 낸다. Exception이면 그 호출이 실패한다. 받은 messages는 calls에 남긴다."""

    responses: list[Any]
    calls: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        self.calls.append(list(messages))
        if not self.responses:
            raise AssertionError("가짜 LLM에 준비한 응답보다 호출이 많습니다.")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return ChatResult(generations=[ChatGeneration(message=response)])


def call(tool_name: str, /, **args) -> AIMessage:
    """agent가 도구 하나를 부르는 응답. 도구의 인자에 name이 있어도 겹치지 않게 도구 이름은 위치로만 받는다."""
    return AIMessage(content="", tool_calls=[{"name": tool_name, "args": args, "id": f"call_{next(_call_ids)}"}])


def ready() -> AIMessage:
    """agent가 도구를 더 부르지 않는 응답."""
    return AIMessage(content="준비됨")


def answer(content: str, *citations: tuple[str, str | None]) -> AIMessage:
    """answer node가 받는 답변. citations는 (source_id, quote)."""
    cited = [{"source_id": source_id, "quote": quote} for source_id, quote in citations]
    return call("AnswerDraft", content=content, citations=cited)
