"""앱 테이블 정의. 구조를 바꾸면 src/db/migrations/versions/에 revision을 함께 추가한다(docs/development.md)."""

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    MetaData,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# constraint에 이름이 있어야 revision에서 이름으로 지우고 바꿀 수 있다.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Consultant(Base):
    __tablename__ = "consultants"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    # 앞뒤 공백을 지우고 소문자로 저장한다. login할 때도 같은 방식으로 바꿔 비교한다.
    email: Mapped[str] = mapped_column(Text, unique=True)
    name: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Conversation(Base):
    __tablename__ = "conversations"

    # API와 LangGraph thread_id에서는 c_{id}로 쓴다.
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    consultant_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("consultants.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="role"),
        CheckConstraint("type IN ('answer', 'clarification', 'abstain')", name="type"),
        # user message에는 type이 없고 assistant message에는 반드시 있다.
        CheckConstraint("(role = 'user') = (type IS NULL)", name="type_only_for_assistant"),
        # 지난 message 조회: conversation 안에서 id 역순으로 읽는다.
        Index("ix_messages_conversation_id_id", "conversation_id", "id"),
    )

    # API에서는 m_{id}로 쓴다. 커지는 순서가 대화 순서이고 before cursor의 기준이다.
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    conversation_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(16))
    type: Mapped[str | None] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    # API의 Citation 목록 그대로. 답변 당시의 사업명을 함께 남긴다.
    citations: Mapped[list[dict]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    options: Mapped[list[str]] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
