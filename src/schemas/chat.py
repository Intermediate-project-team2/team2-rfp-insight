"""conversation과 message의 요청, 응답, SSE event. 형식은 docs/API.md 5, 6, 8, 9번."""

from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field

from src.agents.state import Step

KST = timezone(timedelta(hours=9))


def _to_kst(value: datetime) -> datetime:
    return value.astimezone(KST).replace(microsecond=0)


# DB의 시각(UTC)을 API.md 형식(2026-12-19T10:00:05+09:00)으로 내보낸다.
KstDatetime = Annotated[datetime, AfterValidator(_to_kst)]

# 화면에 그대로 표시하는 진행 문구(docs/API.md 6번).
STATUS_MESSAGES: dict[Step, str] = {
    "analyze": "질문을 분석하는 중입니다",
    "find": "공고를 찾는 중입니다",
    "client": "고객사 정보를 확인하는 중입니다",
    "search": "공고 본문을 검색하는 중입니다",
    "calculate": "계산하는 중입니다",
    "answer": "답변을 작성하는 중입니다",
    "verify": "출처를 확인하는 중입니다",
}


class ConversationCreated(BaseModel):
    conversation_id: str


class ConversationSummary(BaseModel):
    conversation_id: str
    title: str
    updated_at: KstDatetime


class ConversationList(BaseModel):
    conversations: list[ConversationSummary]


class MessageRequest(BaseModel):
    # 최대 길이는 설정(RFP_MAX_QUESTION_LENGTH)이라 endpoint가 검사한다.
    content: str = Field(min_length=1)


class Citation(BaseModel):
    number: int
    # 고객사 프로필을 가리키는 citation은 doc_id와 page가 null이고 client_id와 field가 있다.
    doc_id: str | None
    title: str
    page: int | None
    quote: str | None
    # 고객사 도구(BACKLOG 14단계)가 생기기 전에 저장한 message에는 이 두 key가 없다.
    client_id: str | None = None
    field: str | None = None


class Message(BaseModel):
    """지난 message이자 accepted, result event의 data."""

    message_id: str
    role: Literal["user", "assistant"]
    type: Literal["answer", "clarification", "abstain"] | None
    content: str
    citations: list[Citation]
    options: list[str]
    created_at: KstDatetime


class MessageList(BaseModel):
    messages: list[Message]
    has_more: bool
    is_answering: bool


class Status(BaseModel):
    """status event의 data."""

    step: Step
    message: str

    @classmethod
    def of(cls, step: Step) -> "Status":
        return cls(step=step, message=STATUS_MESSAGES[step])


class StreamError(BaseModel):
    """error event의 data."""

    code: Literal["AGENT_FAILED"] = "AGENT_FAILED"
    message: str = "답변을 만들지 못했습니다. 다시 시도해 주세요."
