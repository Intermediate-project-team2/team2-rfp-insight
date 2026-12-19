"""테스트 공통 준비. DB 테스트는 개발 DB가 아니라 `<DB 이름>_test` 데이터베이스에서 실행한다."""

import asyncio
import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import inspect, make_url, text

from src.db.database import create_engine, create_session_factory
from src.db.models import Base
from src.main import create_app
from src.services.auth_service import AuthService

TEST_SESSION_SECRET = "test-session-secret-0123456789abcdef"
BASE_DATABASE_URL = os.environ.get("RFP_DATABASE_URL")
LOGIN = {"email": "consultant1@example.com", "password": "demo-password"}


@pytest.fixture(autouse=True)
def session_secret(monkeypatch):
    """개발자의 .env와 관계없이 같은 secret으로 cookie를 만든다."""
    monkeypatch.setenv("RFP_SESSION_SECRET", TEST_SESSION_SECRET)


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """테스트를 시작할 때 테스트 전용 데이터베이스를 비어 있는 상태로 새로 만든다."""
    if BASE_DATABASE_URL is None:
        pytest.skip("RFP_DATABASE_URL이 없습니다.")
    base = make_url(BASE_DATABASE_URL)
    url = base.set(database=f"{base.database}_test")
    admin = create_sync_engine(base, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    finally:
        admin.dispose()
    return url.render_as_string(hide_password=False)


@pytest.fixture
def database_url(test_database_url, monkeypatch) -> Iterator[str]:
    """서버가 테스트 DB를 쓰게 하고, 테스트가 끝나면 앱 테이블을 비운다."""
    monkeypatch.setenv("RFP_DATABASE_URL", test_database_url)
    yield test_database_url
    engine = create_sync_engine(test_database_url)
    try:
        with engine.begin() as connection:
            existing = set(inspect(connection).get_table_names())
            tables = [name for name in Base.metadata.tables if name in existing]
            if tables:
                connection.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    finally:
        engine.dispose()


@pytest.fixture
def app_client(database_url) -> Iterator[TestClient]:
    """테스트 DB에 연결해 시작한 서버."""
    with TestClient(create_app()) as client:
        yield client


def add_consultant(database_url: str, email: str, name: str, password: str) -> int:
    async def run() -> int:
        engine = create_engine(database_url)
        try:
            async with create_session_factory(engine)() as session:
                consultant = await AuthService(session).add_consultant(email, name, password)
                return consultant.id
        finally:
            await engine.dispose()

    return asyncio.run(run())


@pytest.fixture
def register(database_url):
    """service로 계정을 등록하는 함수. 등록한 consultant id를 돌려준다."""

    def register(email: str, name: str, password: str) -> int:
        return add_consultant(database_url, email, name, password)

    return register


@pytest.fixture
def consultant_id(app_client, database_url) -> int:
    """등록된 계정 하나. 서버를 먼저 켜서 테이블을 만든 뒤 등록한다."""
    return add_consultant(database_url, LOGIN["email"], "김입찰", LOGIN["password"])


@pytest.fixture
def logged_in_client(app_client, consultant_id) -> TestClient:
    assert app_client.post("/api/auth/login", json=LOGIN).status_code == 200
    return app_client
