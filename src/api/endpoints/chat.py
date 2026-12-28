"""conversation과 message. 형식은 docs/API.md 5, 6, 8, 9번."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.sse import EventSourceResponse, ServerSentEvent

from src.api.deps import ChatServiceDep, CurrentConsultantId, MaxQuestionLength, current_consultant_id
from src.exceptions import INVALID_INPUT_MESSAGE, AppError
from src.schemas.chat import (
    ConversationCreated,
    ConversationList,
    ConversationSummary,
    Message,
    MessageList,
    MessageRequest,
    Status,
    StreamError,
)
from src.services.chat_service import (
    AgentFailed,
    ConversationBusyError,
    ConversationNotFoundError,
    MessageNotFoundError,
    MessageRun,
    Progress,
)
from src.utils.ids import format_conversation_id, format_message_id, parse_conversation_id, parse_message_id

router = APIRouter(prefix="/conversations", tags=["chat"], dependencies=[Depends(current_consultant_id)])


def conversation_not_found() -> AppError:
    return AppError(404, "NOT_FOUND", "대화를 찾을 수 없습니다.")


def invalid_input(message: str = INVALID_INPUT_MESSAGE) -> AppError:
    return AppError(422, "INVALID_INPUT", message)


def to_schema(message) -> Message:
    return Message(
        message_id=format_message_id(message.id),
        role=message.role,
        type=message.type,
        content=message.content,
        citations=message.citations,
        options=message.options,
        created_at=message.created_at,
    )


@router.post("", status_code=201)
async def create_conversation(consultant_id: CurrentConsultantId, chat: ChatServiceDep) -> ConversationCreated:
    conversation_id = await chat.create_conversation(consultant_id)
    return ConversationCreated(conversation_id=format_conversation_id(conversation_id))


@router.get("")
async def list_conversations(consultant_id: CurrentConsultantId, chat: ChatServiceDep) -> ConversationList:
    conversations = await chat.list_conversations(consultant_id)
    return ConversationList(
        conversations=[
            ConversationSummary(
                conversation_id=format_conversation_id(conversation.id),
                title=conversation.title,
                updated_at=conversation.updated_at,
            )
            for conversation in conversations
        ]
    )


async def start_message(
    conversation_id: str,
    body: MessageRequest,
    consultant_id: CurrentConsultantId,
    chat: ChatServiceDep,
    max_question_length: MaxQuestionLength,
) -> MessageRun:
    """stream을 시작하기 전에 끝나는 일. 여기서 난 error는 SSE가 아니라 JSON으로 응답한다."""
    if not body.content.strip():
        raise invalid_input("질문을 입력해 주세요.")
    if len(body.content) > max_question_length:
        raise invalid_input(f"질문은 {max_question_length:,}자까지 보낼 수 있습니다.")
    number = parse_conversation_id(conversation_id)
    if number is None:
        raise conversation_not_found()
    try:
        return await chat.send_message(consultant_id, number, body.content)
    except ConversationNotFoundError:
        raise conversation_not_found() from None
    except ConversationBusyError:
        raise AppError(
            409, "CONVERSATION_BUSY", "앞 질문에 답변하는 중입니다. 답변이 끝난 뒤 다시 보내 주세요."
        ) from None


@router.post("/{conversation_id}/messages", response_class=EventSourceResponse)
async def send_message(run: Annotated[MessageRun, Depends(start_message)]) -> AsyncIterator[ServerSentEvent]:
    yield ServerSentEvent(event="accepted", data=to_schema(run.question))
    async for event in run.events():
        if isinstance(event, Progress):
            yield ServerSentEvent(event="status", data=Status.of(event.step))
        elif isinstance(event, AgentFailed):
            yield ServerSentEvent(event="error", data=StreamError())
        else:
            yield ServerSentEvent(event="result", data=to_schema(event))


@router.get("/{conversation_id}/messages")
async def list_messages(
    conversation_id: str,
    consultant_id: CurrentConsultantId,
    chat: ChatServiceDep,
    before: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> MessageList:
    number = parse_conversation_id(conversation_id)
    if number is None:
        raise conversation_not_found()
    before_number = None
    if before is not None:
        before_number = parse_message_id(before)
        if before_number is None:
            raise invalid_input()
    try:
        page = await chat.list_messages(consultant_id, number, before=before_number, limit=limit)
    except ConversationNotFoundError:
        raise conversation_not_found() from None
    except MessageNotFoundError:
        raise invalid_input() from None
    return MessageList(
        messages=[to_schema(message) for message in page.messages],
        has_more=page.has_more,
        is_answering=page.is_answering,
    )
