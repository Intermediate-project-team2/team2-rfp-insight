"""앱 테이블 정의. 구조를 바꾸면 src/db/migrations/versions/에 revision을 함께 추가한다(docs/development.md)."""

from datetime import date, datetime, time

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    Time,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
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


class Document(Base):
    """공고 한 건의 metadata. 컬럼 이름은 데이터 파트의 CSV 열 이름과 같다(docs/API.md의 metadata 조회)."""

    __tablename__ = "documents"

    # R023 형식. 데이터 파트가 정한 값을 그대로 쓴다.
    doc_id: Mapped[str] = mapped_column(Text, primary_key=True)
    # 내용이 같은 다른 공고. 두 공고 모두 저장하고 여기에 원래 공고를 적는다.
    duplicate_of: Mapped[str | None] = mapped_column(Text, ForeignKey("documents.doc_id"))
    # NFC로 저장한다. PDF를 찾는 기준이다.
    file_name: Mapped[str] = mapped_column(Text, unique=True)
    agency: Mapped[str] = mapped_column(Text)
    project_name: Mapped[str] = mapped_column(Text)
    # 값 하나. 컨설팅·PMC처럼 가운뎃점이 있어도 나누지 않는다.
    category: Mapped[str] = mapped_column(Text)
    domain: Mapped[list[str]] = mapped_column(ARRAY(Text))
    tech_tags: Mapped[list[str]] = mapped_column(ARRAY(Text))
    keywords: Mapped[list[str]] = mapped_column(ARRAY(Text))
    budget_krw: Mapped[int | None] = mapped_column(BigInteger)
    budget_type: Mapped[str | None] = mapped_column(Text)
    vat_included: Mapped[bool | None] = mapped_column(Boolean)
    # *_page는 PDF page 번호(1부터)다.
    budget_page: Mapped[int | None] = mapped_column(Integer)
    budget_quote: Mapped[str | None] = mapped_column(Text)
    duration_days: Mapped[int | None] = mapped_column(Integer)
    duration_basis: Mapped[str | None] = mapped_column(Text)
    duration_text: Mapped[str | None] = mapped_column(Text)
    duration_page: Mapped[int | None] = mapped_column(Integer)
    # 마감은 KST다. 날짜만 아는 마감은 time이 없고, raw는 CSV의 bid_deadline 값 그대로다.
    bid_deadline_date: Mapped[date | None] = mapped_column(Date)
    bid_deadline_time: Mapped[time | None] = mapped_column(Time)
    bid_deadline_raw: Mapped[str | None] = mapped_column(Text)
    deadline_page: Mapped[int | None] = mapped_column(Integer)
    deadline_quote: Mapped[str | None] = mapped_column(Text)
    deadline_source: Mapped[str | None] = mapped_column(Text)
    notice_no: Mapped[str | None] = mapped_column(Text)
    notice_date: Mapped[date | None] = mapped_column(Date)
