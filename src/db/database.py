"""PostgreSQL 연결. 테이블 정의는 여기에 두지 않는다."""

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine


def create_engine(database_url: str) -> AsyncEngine:
    # 쉬는 동안 끊긴 연결은 쓰기 전에 다시 맺는다.
    return create_async_engine(database_url, pool_pre_ping=True)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def check_connection(engine: AsyncEngine) -> None:
    """연결할 수 없으면 exception을 낸다."""
    async with engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


def create_checkpointer_pool(database_url: str) -> AsyncConnectionPool:
    """LangGraph checkpointer(AsyncPostgresSaver)가 쓰는 psycopg 연결 pool. `async with`로 열고 닫는다.

    AsyncPostgresSaver는 SQLAlchemy를 쓰지 않으므로 같은 DB에 연결을 따로 둔다.
    autocommit, dict_row, prepare_threshold는 AsyncPostgresSaver가 요구하는 설정이다.
    """
    conninfo = make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)
    return AsyncConnectionPool(
        conninfo,
        open=False,
        # 쉬는 동안 끊긴 연결은 쓰기 전에 다시 맺는다.
        check=AsyncConnectionPool.check_connection,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
