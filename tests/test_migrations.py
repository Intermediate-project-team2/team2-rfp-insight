"""DB 구조 버전 관리(docs/development.md). head 확인 외에는 RFP_DATABASE_URL이 있을 때만 실행한다."""

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import inspect, text

from src.db.migrate import MigrationError, alembic_config, include_name
from src.db.models import Base
from src.main import create_app

APP_TABLES = {
    "consultants",
    "conversations",
    "messages",
    "documents",
    "clients",
    "client_qualifications",
    "client_projects",
    "client_staff",
}


def run_alembic(database_url: str, operation, revision: str) -> None:
    engine = create_sync_engine(database_url)
    try:
        with engine.begin() as connection:
            config = alembic_config()
            config.attributes["connection"] = connection
            operation(config, revision)
    finally:
        engine.dispose()


def table_names(database_url: str) -> set[str]:
    engine = create_sync_engine(database_url)
    try:
        with engine.connect() as connection:
            return set(inspect(connection).get_table_names())
    finally:
        engine.dispose()


def set_version(database_url: str, revision: str) -> None:
    engine = create_sync_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text("UPDATE alembic_version SET version_num = :v"), {"v": revision})
    finally:
        engine.dispose()


def test_revisions_have_one_head():
    # 두 PR이 같은 revision 다음에 각자 revision을 만들면 head가 2개가 된다.
    assert len(ScriptDirectory.from_config(alembic_config()).get_heads()) == 1


def test_server_start_creates_tables_on_empty_database(database_url):
    run_alembic(database_url, command.downgrade, "base")
    assert APP_TABLES.isdisjoint(table_names(database_url))

    with TestClient(create_app()):
        pass

    assert APP_TABLES <= table_names(database_url)


def test_models_match_migrations(database_url):
    with TestClient(create_app()):
        pass
    engine = create_sync_engine(database_url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection, opts={"include_name": include_name})
            assert compare_metadata(context, Base.metadata) == []
    finally:
        engine.dispose()


def test_tables_outside_models_are_not_compared(database_url):
    # 3단계의 checkpoint 테이블처럼 Alembic이 관리하지 않는 테이블을 지우는 revision이 만들어지면 안 된다.
    with TestClient(create_app()):
        pass
    engine = create_sync_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE checkpoints_for_test (id integer)"))
            context = MigrationContext.configure(connection, opts={"include_name": include_name})
            assert compare_metadata(context, Base.metadata) == []
            connection.execute(text("DROP TABLE checkpoints_for_test"))
    finally:
        engine.dispose()


def test_server_does_not_start_when_database_is_newer_than_code(database_url):
    with TestClient(create_app()):
        pass
    head = ScriptDirectory.from_config(alembic_config()).get_current_head()
    set_version(database_url, "9999")
    try:
        with pytest.raises(MigrationError, match="9999"):
            with TestClient(create_app()):
                pass
    finally:
        set_version(database_url, head)


def test_similar_name_search_is_available_after_server_start(database_url):
    # crud.search_documents가 쓰는 pg_trgm 확장. revision 0004가 켠다.
    run_alembic(database_url, command.downgrade, "base")
    with TestClient(create_app()):
        pass
    engine = create_sync_engine(database_url)
    try:
        with engine.connect() as connection:
            assert connection.execute(text("SELECT word_similarity('가로등', '가로등')")).scalar() == 1.0
    finally:
        engine.dispose()
