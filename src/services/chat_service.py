"""conversation과 message. 서버를 켤 때 한 번 만들고, DB session은 필요할 때 직접 연다(docs/ARCHITECTURE.md 8장)."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.db import crud


class ChatService:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def create_conversation(self, consultant_id: int) -> int:
        async with self._session_factory() as session:
            conversation = await crud.add_conversation(session, consultant_id)
            await session.commit()
            return conversation.id
