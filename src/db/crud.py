"""PostgreSQL 조회와 저장. service와 에이전트 도구가 같은 함수를 쓴다. commit은 부르는 쪽이 한다."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Consultant, Conversation, Message


async def get_consultant(session: AsyncSession, consultant_id: int) -> Consultant | None:
    return await session.get(Consultant, consultant_id)


async def get_consultant_by_email(session: AsyncSession, email: str) -> Consultant | None:
    return await session.scalar(select(Consultant).where(Consultant.email == email))


async def add_consultant(session: AsyncSession, email: str, name: str, password_hash: str) -> Consultant:
    consultant = Consultant(email=email, name=name, password_hash=password_hash)
    session.add(consultant)
    await session.flush()
    return consultant


async def add_conversation(session: AsyncSession, consultant_id: int) -> Conversation:
    conversation = Conversation(consultant_id=consultant_id)
    session.add(conversation)
    await session.flush()
    return conversation


async def get_conversation(session: AsyncSession, conversation_id: int, consultant_id: int) -> Conversation | None:
    """다른 consultant의 conversation은 없는 것으로 본다."""
    return await session.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.consultant_id == consultant_id)
    )


async def add_message(
    session: AsyncSession,
    conversation_id: int,
    *,
    role: str,
    content: str,
    type: str | None = None,
    citations: list[dict] | None = None,
    options: list[str] | None = None,
) -> Message:
    message = Message(
        conversation_id=conversation_id,
        role=role,
        type=type,
        content=content,
        citations=citations or [],
        options=options or [],
    )
    session.add(message)
    await session.flush()
    return message


async def get_message(session: AsyncSession, conversation_id: int, message_id: int) -> Message | None:
    return await session.scalar(
        select(Message).where(Message.id == message_id, Message.conversation_id == conversation_id)
    )


async def get_last_message(session: AsyncSession, conversation_id: int) -> Message | None:
    messages = await list_messages(session, conversation_id, before=None, limit=1)
    return messages[0] if messages else None


async def list_messages(session: AsyncSession, conversation_id: int, *, before: int | None, limit: int) -> list[Message]:
    """최신 message부터 limit건. before가 있으면 그 message보다 오래된 것만."""
    query = select(Message).where(Message.conversation_id == conversation_id)
    if before is not None:
        query = query.where(Message.id < before)
    return list(await session.scalars(query.order_by(Message.id.desc()).limit(limit)))
