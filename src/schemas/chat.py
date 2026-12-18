"""conversation과 message의 요청, 응답, SSE event. 형식은 docs/API.md 5, 6, 8, 9번."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ConversationCreated(BaseModel):
    conversation_id: str


class ConversationSummary(BaseModel):
    conversation_id: str
    title: str
    updated_at: datetime


class ConversationList(BaseModel):
    conversations: list[ConversationSummary]


class MessageRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)


class Citation(BaseModel):
    number: int
    doc_id: str
    title: str
    page: int | None
    quote: str | None


class Message(BaseModel):
    """지난 message이자 accepted, result event의 data."""

    message_id: str
    role: Literal["user", "assistant"]
    type: Literal["answer", "clarification", "abstain"] | None
    content: str
    citations: list[Citation]
    options: list[str]
    created_at: datetime


class MessageList(BaseModel):
    messages: list[Message]
    has_more: bool
    is_answering: bool


class Status(BaseModel):
    """status event의 data."""

    step: Literal["analyze", "find", "summary", "search", "calculate", "answer", "verify"]
    message: str
