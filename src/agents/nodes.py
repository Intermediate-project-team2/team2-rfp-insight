"""그래프의 node. LLM과 도구는 graph.py의 build_graph가 넘겨 준다."""

import json
import logging
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, RemoveMessage, SystemMessage, ToolMessage
from langchain_core.tools import BaseTool
from langgraph.config import get_config
from pydantic import BaseModel, Field, ValidationError

from src.agents.prompts import AGENT_PROMPT, ANSWER_PROMPT, REWRITE_PROMPT
from src.agents.state import AgentResult, AgentState, Citation, RejectedDraft, Source, Step, send_status

logger = logging.getLogger(__name__)

KST = timezone(timedelta(hours=9))
WEEKDAYS = "월화수목금토일"
MAX_QUOTE_LENGTH = 500  # docs/API.md의 citations[].quote
MAX_ANSWER_ATTEMPTS = 2  # 번호나 출처가 틀리면 한 번만 다시 쓴다.

# 도구를 부를 때 보내는 진행 단계(docs/API.md의 step 표)
TOOL_STEPS: dict[str, Step] = {
    "select_rfp_with_metadata": "find",
    "select_metadata_with_doc_ids": "find",
    "select_clients_with_profile": "client",
    "select_profile_with_client_ids": "client",
    "retrieve_with_query_and_doc_ids": "search",
    "calculate": "calculate",
    "days_between": "calculate",
}

_MARKER = re.compile(r"\[(\d+)\]")


class AnswerFormatError(Exception):
    """LLM이 쓴 답변의 번호와 출처가 맞지 않는다. 답변을 저장하지 않는다."""


class DraftCitation(BaseModel):
    source_id: str = Field(description="도구 결과에 있는 source_id를 그대로 쓴다.")
    quote: str | None = Field(
        description="본문 chunk를 인용할 때만, 그 chunk의 text에서 근거가 되는 문장 하나를 글자 그대로 옮긴다. 그 밖에는 null"
    )


class AnswerDraft(BaseModel):
    """사용자에게 보낼 답변."""

    content: str = Field(description="답변 본문. Markdown. 근거가 있는 문장 끝에 [1], [2]처럼 citations의 순서 번호를 붙인다.")
    citations: list[DraftCitation] = Field(description="content의 [1], [2], ...에 순서대로 대응하는 출처. 없으면 빈 리스트")


def kst_today() -> date:
    return datetime.now(KST).date()


def _describe_today(today: date) -> str:
    return f"{today.isoformat()} {WEEKDAYS[today.weekday()]}요일"


def drop_unanswered_tool_calls(messages: list[AnyMessage]) -> list[AnyMessage]:
    """도구를 부르다 실패해 결과가 없는 도구 호출을 뺀다. 그대로 보내면 OpenAI가 요청을 거절한다."""
    answered = {message.tool_call_id for message in messages if isinstance(message, ToolMessage)}
    dropped: set[str] = set()
    kept: list[AnyMessage] = []
    for message in messages:
        if isinstance(message, AIMessage) and message.tool_calls:
            call_ids = {call["id"] for call in message.tool_calls}
            if not call_ids <= answered:
                dropped |= call_ids
                continue
        if isinstance(message, ToolMessage) and message.tool_call_id in dropped:
            continue
        kept.append(message)
    return kept


def _one_line(text: str) -> str:
    return " ".join(text.split())


def _quote_page(text: str, spans: list, quote: str) -> int | None:
    """chunk의 text에서 quote가 시작하는 곳의 page. spans가 없거나 text와 맞지 않으면 None.

    spans는 text를 이루는 조각의 (앞 조각과의 구분자, page, 시작, 끝)이다. 시작과 끝은 원문 그 page의 위치라서,
    조각과 구분자의 길이를 앞에서부터 더해 text 안의 위치로 바꾼다. 첫 조각의 구분자는 text에 없다.
    같은 문구가 여러 번 나오면 처음 나온 곳, quote가 두 page에 걸치면 시작하는 page다.
    """
    # 조각이 text에서 끝나는 위치와 그 조각의 page
    ends: list[tuple[int, int]] = []
    cursor = 0
    for index, (separator, page, start, end) in enumerate(spans):
        if index:
            cursor += len(separator)
        cursor += end - start
        ends.append((cursor, page))
    if cursor != len(text):
        return None
    # quote는 _one_line을 거쳤으므로 text도 같은 규칙으로 바꾸고, 바꾼 글자마다 text에서의 위치를 적어 둔다.
    line: list[str] = []
    positions: list[int] = []
    for word in re.finditer(r"\S+", text):
        if line:
            line.append(" ")
            positions.append(word.start())
        line.extend(word.group())
        positions.extend(range(word.start(), word.end()))
    found = "".join(line).find(quote)
    if not quote or found < 0:
        return None
    return next(page for end, page in ends if positions[found] < end)


def build_citations(draft: AnswerDraft, sources: dict[str, Source]) -> list[Citation]:
    """LLM이 고른 source_id를 Citation으로 바꾼다. doc_id, title, page, client_id, field는 도구가 찾은 값만 쓴다.

    본문 chunk의 page는 chunk의 시작 page가 아니라 quote가 있는 page다. 찾지 못하면 시작 page다.
    """
    used = {int(number) for number in _MARKER.findall(draft.content)}
    if used != set(range(1, len(draft.citations) + 1)):
        raise AnswerFormatError(
            f"답변 본문의 번호와 출처 목록이 맞지 않습니다: 본문의 번호 {sorted(used)}, 출처 {len(draft.citations)}개"
        )
    unknown = [cited.source_id for cited in draft.citations if cited.source_id not in sources]
    if unknown:
        raise AnswerFormatError(f"도구 결과에 없는 출처를 인용했습니다: {json.dumps(unknown, ensure_ascii=False)}")
    citations: list[Citation] = []
    for number, cited in enumerate(draft.citations, start=1):
        source = sources[cited.source_id]
        page = source["page"]
        quote = None
        if source["text"] is not None:
            if source["quote_is_text"]:
                quote = source["text"]
            elif cited.quote is not None and _one_line(cited.quote) in _one_line(source["text"]):
                # 원문에 없는 문장은 quote로 내보내지 않는다.
                quote = _one_line(cited.quote)
                # 이전에 저장된 출처에는 spans가 없다.
                found = _quote_page(source["text"], source.get("spans") or [], quote)
                if found is not None:
                    page = found
        citations.append(
            Citation(
                number=number,
                doc_id=source["doc_id"],
                title=source["title"],
                page=page,
                quote=quote[:MAX_QUOTE_LENGTH] if quote else None,
                # 고객사 도구가 생기기 전에 checkpoint에 저장한 출처에는 이 두 key가 없다.
                client_id=source.get("client_id"),
                field=source.get("field"),
            )
        )
    return citations


def make_agent(llm: BaseChatModel, tools: list[BaseTool], today: Callable[[], date]):
    llm_with_tools = llm.bind_tools(tools)

    async def agent(state: AgentState) -> AgentState:
        """도구를 더 부를지 정한다."""
        send_status("analyze")
        system = SystemMessage(AGENT_PROMPT.format(today=_describe_today(today())))
        response = await llm_with_tools.ainvoke([system, *drop_unanswered_tool_calls(state["messages"])])
        return {"messages": [response]}

    return agent


def make_tools(tools: list[BaseTool]):
    tools_by_name = {tool.name: tool for tool in tools}

    async def run_tools(state: AgentState) -> AgentState:
        """agent가 고른 도구를 차례로 실행한다. 도구가 찾은 근거는 sources에 쌓는다."""
        messages: list[ToolMessage] = []
        sources: dict[str, Source] = {}
        for call in state["messages"][-1].tool_calls:
            name = call["name"]
            tool = tools_by_name.get(name)
            if tool is None:
                available = ", ".join(tools_by_name)
                content = f"도구 오류: {name}이라는 도구는 없습니다. 쓸 수 있는 도구: {available}"
                messages.append(ToolMessage(content=content, tool_call_id=call["id"], name=name, status="error"))
                continue
            send_status(TOOL_STEPS[name])
            try:
                result: ToolMessage = await tool.ainvoke(call)
            except ValidationError as error:
                # 인자가 틀리면 LLM이 고쳐서 다시 부를 수 있게 알려 준다. 그 밖의 실패는 답변 실패로 끝낸다.
                details = "; ".join(f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors())
                content = f"인자 오류: {details}. 인자를 고쳐서 다시 호출하세요."
                messages.append(ToolMessage(content=content, tool_call_id=call["id"], name=name, status="error"))
                continue
            # artifact(출처)는 sources에만 둔다.
            messages.append(ToolMessage(content=result.content, tool_call_id=call["id"], name=name))
            sources.update({source["source_id"]: source for source in result.artifact or []})
        return {"messages": messages, "sources": sources}

    return run_tools


def make_answer(llm: BaseChatModel, today: Callable[[], date]):
    llm_for_answer = llm.with_structured_output(AnswerDraft)

    async def answer(state: AgentState) -> AgentState:
        """모은 정보로 답변을 쓰고 출처를 붙인다. 번호나 출처가 틀리면 이유를 알려 주고 한 번 다시 쓰게 한다."""
        send_status("answer")
        # 마지막 message는 agent의 "준비됨"이다. LLM에 보내지 않고, 지운 뒤 그 자리에 답변을 저장한다.
        # 답변에는 새 id를 준다. LLM 제공자가 준 id에 다른 내용을 담으면 그 id의 원래 응답과 어긋난다.
        *history, ready = state["messages"]
        system = SystemMessage(ANSWER_PROMPT.format(today=_describe_today(today())))
        prompt: list[AnyMessage] = [system, *drop_unanswered_tool_calls(history)]
        rejected: list[RejectedDraft] = []
        while True:
            draft: AnswerDraft = await llm_for_answer.ainvoke(prompt)
            try:
                citations = build_citations(draft, state.get("sources", {}))
                break
            except AnswerFormatError as error:
                reason = str(error)
                source_ids = [cited.source_id for cited in draft.citations]
                rejected.append(RejectedDraft(reason=reason, content=draft.content, source_ids=source_ids))
                # 답변 본문은 log에 남기지 않는다. 본문은 checkpoint에서 본다(scripts/trace_conversation.py).
                logger.warning(
                    "답변의 출처가 틀림: conversation_id=%s, attempt=%d/%d, reason=%s, source_ids=%s",
                    get_config()["configurable"].get("thread_id"),
                    len(rejected),
                    MAX_ANSWER_ATTEMPTS,
                    reason,
                    json.dumps(source_ids, ensure_ascii=False),
                )
                if len(rejected) == MAX_ANSWER_ATTEMPTS:
                    # 실패하면 state가 저장되지 않는다. LangGraph가 checkpoint에 남기는 오류 문구에 버린 답변을 담는다.
                    raise AnswerFormatError(json.dumps(rejected, ensure_ascii=False)) from error
                prompt += [AIMessage(draft.model_dump_json()), HumanMessage(REWRITE_PROMPT.format(reason=reason))]
        return {
            "messages": [RemoveMessage(id=ready.id), AIMessage(content=draft.content)],
            "result": AgentResult(type="answer", content=draft.content, citations=citations),
            "rejected_drafts": rejected,
        }

    return answer
