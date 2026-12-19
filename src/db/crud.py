"""PostgreSQL 조회와 저장. service와 에이전트 도구가 같은 함수를 쓴다. commit은 부르는 쪽이 한다."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.models import Consultant, Conversation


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
