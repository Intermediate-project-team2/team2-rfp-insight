"""서버를 켤 때 DB 구조를 최신 revision으로 맞춘다. 규칙은 docs/development.md를 따른다."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.util.exc import CommandError
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from src.db.models import Base

MIGRATIONS_DIR = Path(__file__).with_name("migrations")


class MigrationError(RuntimeError):
    """DB 구조를 최신으로 맞추지 못함. 다른 branch에서 올린 revision이 DB에 남은 경우가 많다."""


def include_name(name: str | None, type_: str, parent_names: dict) -> bool:
    """models.py에 있는 테이블만 비교한다.

    checkpoint 테이블은 AsyncPostgresSaver가 관리한다. 비교 대상에 넣으면 autogenerate가 지우는 revision을 만든다.
    """
    if type_ == "table":
        return name in Base.metadata.tables
    return True


def alembic_config() -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    return config


def _upgrade(connection: Connection) -> None:
    config = alembic_config()
    # env.py가 새로 연결하지 않고 이 연결을 쓴다.
    config.attributes["connection"] = connection
    command.upgrade(config, "head")


async def upgrade_to_head(engine: AsyncEngine) -> None:
    try:
        async with engine.begin() as connection:
            await connection.run_sync(_upgrade)
    except CommandError as error:
        raise MigrationError(
            f"DB 구조를 최신으로 맞추지 못했습니다({error}). "
            "다른 branch에서 올린 revision이면 docs/development.md의 'DB 구조 버전'을 확인하세요."
        ) from None
