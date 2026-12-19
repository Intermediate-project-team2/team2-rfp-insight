"""Alembic 실행 환경. 서버 시작(src/db/migrate.py)과 alembic 명령이 함께 쓴다."""

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.engine import Connection

from src.config import ConfigurationError, load_settings
from src.db.database import create_engine
from src.db.migrate import include_name
from src.db.models import Base

config = context.config
target_metadata = Base.metadata


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata, include_name=include_name)
    with context.begin_transaction():
        context.run_migrations()


async def run_with_new_connection() -> None:
    """alembic 명령으로 실행할 때. 주소는 서버와 같이 src/config.py에서 읽는다."""
    settings = load_settings()
    if settings.database_url is None:
        raise ConfigurationError("RFP_DATABASE_URL이 없습니다. .env.example을 참고해 설정하세요.")
    engine = create_engine(settings.database_url)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    raise ConfigurationError("SQL만 출력하는 offline mode는 쓰지 않습니다. --sql 없이 실행하세요.")

connection = config.attributes.get("connection")
if connection is not None:
    run_migrations(connection)
else:
    if config.config_file_name is not None:
        fileConfig(config.config_file_name)
    asyncio.run(run_with_new_connection())
