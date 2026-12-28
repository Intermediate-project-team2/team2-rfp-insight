"""conversation과 message. 서버를 켤 때 한 번 만들고, DB session은 필요할 때 직접 연다(docs/ARCHITECTURE.md 8장).

그래프는 요청과 별개의 task로 실행한다. Web이 연결을 끊어도 끝까지 실행해 답변을 저장한다.
"""

import asyncio
import logging
import traceback
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import HumanMessage
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, StateSnapshot
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.agents.state import AgentResult, Clarification, Step
from src.db import crud
from src.db.models import Message
from src.utils.ids import format_conversation_id, format_message_id

logger = logging.getLogger(__name__)

# 목록에 보여 주는 최대 conversation 수(docs/API.md의 GET /conversations).
MAX_LISTED_CONVERSATIONS = 50


class ConversationNotFoundError(Exception):
    """conversation이 없거나 다른 consultant의 것이다."""


class ConversationBusyError(Exception):
    """앞 질문의 답변을 만드는 중이다."""


class MessageNotFoundError(Exception):
    """before로 받은 message가 이 conversation에 없다."""


@dataclass(frozen=True)
class Progress:
    """그래프가 알린 진행 단계."""

    step: Step


@dataclass(frozen=True)
class AgentFailed:
    """답변을 만들지 못했다. 답변은 저장되지 않았고, 같은 질문을 다시 보내면 재시도한다."""


# 답변을 기다리는 쪽이 받는 것. 저장된 답변(Message) 또는 AgentFailed로 끝난다.
RunEvent = Progress | Message | AgentFailed


class MessageRun:
    """질문 하나의 처리. question은 저장된 user message다."""

    def __init__(self, question: Message, queue: "asyncio.Queue[RunEvent | None]") -> None:
        self.question = question
        self._queue = queue

    async def events(self) -> AsyncIterator[RunEvent]:
        while (event := await self._queue.get()) is not None:
            yield event


@dataclass(frozen=True)
class _Turn:
    """이번에 처리할 user message와, 그래프에 어떻게 넘길지 정하는 데 필요한 사실."""

    question: Message
    is_retry: bool  # 답변 없이 끝난 같은 질문을 다시 보냄
    is_reply: bool  # 되묻기에 대한 답


@dataclass(frozen=True)
class MessagePage:
    messages: list[Message]  # 오래된 순
    has_more: bool
    is_answering: bool


class ChatService:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession], graph: CompiledStateGraph) -> None:
        self._session_factory = session_factory
        self._graph = graph
        # 답변 중인 conversation. 메모리에만 두므로 uvicorn worker는 1개여야 하고, 재시작하면 비워진다.
        self._answering: set[int] = set()
        self._tasks: set[asyncio.Task[None]] = set()

    async def create_conversation(self, consultant_id: int) -> int:
        async with self._session_factory() as session:
            conversation = await crud.add_conversation(session, consultant_id)
            await session.commit()
            return conversation.id

    async def list_conversations(self, consultant_id: int) -> list[crud.ConversationOverview]:
        """질문한 conversation을 최근 활동순으로 돌려준다."""
        async with self._session_factory() as session:
            return await crud.list_conversations(session, consultant_id, limit=MAX_LISTED_CONVERSATIONS)

    async def send_message(self, consultant_id: int, conversation_id: int, content: str) -> MessageRun:
        """질문을 저장하고 그래프 실행을 시작한다. 진행 상태와 답변은 MessageRun.events()로 받는다."""
        async with self._session_factory() as session:
            if await crud.get_conversation(session, conversation_id, consultant_id) is None:
                raise ConversationNotFoundError
            # 확인과 등록 사이에 await가 없어야 두 요청이 함께 통과하지 않는다.
            if conversation_id in self._answering:
                raise ConversationBusyError
            self._answering.add(conversation_id)
            try:
                recent = await crud.list_messages(session, conversation_id, before=None, limit=2)
                last = recent[0] if recent else None
                # 답변 없이 끝난 질문을 다시 보낸 것이면 새로 저장하지 않는다.
                is_retry = last is not None and last.role == "user" and last.content == content
                question = last if is_retry else await crud.add_message(session, conversation_id, role="user", content=content)
                # 이 질문 바로 앞의 message가 되묻기면, 질문이 아니라 그 답이다.
                previous = (recent[1] if len(recent) > 1 else None) if is_retry else last
                turn = _Turn(question, is_retry, is_reply=previous is not None and previous.type == "clarification")
                await session.commit()
            except BaseException:
                self._answering.discard(conversation_id)
                raise

        queue: asyncio.Queue[RunEvent | None] = asyncio.Queue()
        task = asyncio.create_task(self._run(conversation_id, turn, queue))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return MessageRun(question, queue)

    async def list_messages(
        self, consultant_id: int, conversation_id: int, *, before: int | None, limit: int
    ) -> MessagePage:
        # message보다 먼저 읽는다. 뒤에 읽으면 그 사이에 끝난 답변이 목록에 없는데도 false가 된다.
        is_answering = conversation_id in self._answering
        async with self._session_factory() as session:
            if await crud.get_conversation(session, conversation_id, consultant_id) is None:
                raise ConversationNotFoundError
            if before is not None and await crud.get_message(session, conversation_id, before) is None:
                raise MessageNotFoundError
            # 한 건 더 읽어서 더 오래된 message가 있는지 확인한다.
            newest_first = await crud.list_messages(session, conversation_id, before=before, limit=limit + 1)
        return MessagePage(
            messages=newest_first[:limit][::-1], has_more=len(newest_first) > limit, is_answering=is_answering
        )

    async def close(self) -> None:
        """서버를 끌 때 부른다. 실행 중인 답변은 취소하고, 같은 질문을 다시 보내면 이어서 실행한다."""
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(self, conversation_id: int, turn: _Turn, queue: "asyncio.Queue[RunEvent | None]") -> None:
        outcome: RunEvent | None = None
        try:
            outcome = await self._answer(conversation_id, turn, queue)
        except Exception as error:
            # 오류 문구는 남기지 않는다. OpenAI의 오류 문구에는 API key의 일부가 들어 있을 수 있다.
            # 대신 오류 종류와 실패한 위치(파일, 줄, 함수)를 남긴다.
            logger.error(
                "답변 생성 실패: conversation_id=%d, message_id=%d, error=%s\n%s",
                conversation_id,
                turn.question.id,
                type(error).__name__,
                "".join(traceback.format_tb(error.__traceback__)),
            )
            outcome = AgentFailed()
        finally:
            # 결과를 받은 쪽이 바로 조회해도 is_answering이 false이도록 먼저 지운다.
            self._answering.discard(conversation_id)
            if outcome is not None:
                queue.put_nowait(outcome)
            queue.put_nowait(None)

    async def _answer(self, conversation_id: int, turn: _Turn, queue: "asyncio.Queue[RunEvent | None]") -> Message:
        config = {"configurable": {"thread_id": format_conversation_id(conversation_id)}}
        state = await self._graph.aget_state(config)
        # 그래프는 이미 되물었는데 그 message를 저장하지 못한 경우에는 다시 실행하지 않고 저장만 한다.
        clarification_not_saved = bool(state.interrupts) and not turn.is_reply
        if not clarification_not_saved:
            async for chunk in self._graph.astream(self._choose_input(state, turn), config, stream_mode="custom"):
                queue.put_nowait(Progress(chunk["step"]))
            state = await self._graph.aget_state(config)

        if state.interrupts:
            clarification: Clarification = state.interrupts[0].value
            fields = {"type": "clarification", "content": clarification["content"], "options": clarification["options"]}
        else:
            result: AgentResult = state.values["result"]
            fields = {"type": result["type"], "content": result["content"], "citations": result["citations"]}
        async with self._session_factory() as session:
            answer = await crud.add_message(session, conversation_id, role="assistant", **fields)
            await session.commit()
        return answer

    @staticmethod
    def _choose_input(state: StateSnapshot, turn: _Turn) -> Any:
        question = turn.question
        if state.interrupts:
            # 되묻기에 대한 답. 어떤 내용이든 답으로 넘긴다.
            return Command(resume=question.content)
        if turn.is_retry and state.next:
            # 끝나지 않은 step이 남아 있으면 거기서부터 이어서 실행한다.
            return None
        return {"messages": [HumanMessage(question.content, id=format_message_id(question.id))], "result": None}
