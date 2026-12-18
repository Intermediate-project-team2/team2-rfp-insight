"""conversation과 message. conversation 생성 외에는 아직 mock이라 무엇을 보내도 같은 응답을 반환한다."""

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.sse import EventSourceResponse, ServerSentEvent

from src.api import mock_responses
from src.api.deps import ChatServiceDep, CurrentConsultantId, current_consultant_id
from src.schemas.chat import ConversationCreated, ConversationList, MessageList, MessageRequest
from src.utils.ids import format_conversation_id

# 한꺼번에 보내면 Frontend가 진행 문구와 stream 읽기를 확인할 수 없다.
MOCK_EVENT_INTERVAL_SECONDS = 0.3

router = APIRouter(prefix="/conversations", tags=["chat"], dependencies=[Depends(current_consultant_id)])


@router.post("", status_code=201)
async def create_conversation(consultant_id: CurrentConsultantId, chat: ChatServiceDep) -> ConversationCreated:
    conversation_id = await chat.create_conversation(consultant_id)
    return ConversationCreated(conversation_id=format_conversation_id(conversation_id))


@router.get("")
async def list_conversations() -> ConversationList:
    return mock_responses.CONVERSATIONS


@router.post("/{conversation_id}/messages", response_class=EventSourceResponse)
async def send_message(
    conversation_id: str, body: MessageRequest
) -> AsyncIterator[ServerSentEvent]:
    yield ServerSentEvent(event="accepted", data=mock_responses.QUESTION)
    for status in mock_responses.STATUSES:
        await asyncio.sleep(MOCK_EVENT_INTERVAL_SECONDS)
        yield ServerSentEvent(event="status", data=status)
    await asyncio.sleep(MOCK_EVENT_INTERVAL_SECONDS)
    yield ServerSentEvent(event="result", data=mock_responses.ANSWER)


@router.get("/{conversation_id}/messages")
async def list_messages(
    conversation_id: str,
    before: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> MessageList:
    return mock_responses.MESSAGES
