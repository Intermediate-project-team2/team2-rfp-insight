"""앱 테이블 정의. 구조를 바꾸면 src/db/migrations/versions/에 revision을 함께 추가한다(docs/development.md)."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Identity, MetaData, Text, func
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
