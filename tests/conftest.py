"""테스트 공통 준비. DB 테스트는 개발 DB가 아니라 `<DB 이름>_test` 데이터베이스에서 실행한다."""

import asyncio
import json
import os
import re
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mock_graph import build_mock_graph
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import inspect, make_url, text

from src.__main__ import main
from src.db.database import create_engine, create_session_factory
from src.db.models import Base
from src.main import create_app
from src.services.auth_service import AuthService

TEST_SESSION_SECRET = "test-session-secret-0123456789abcdef"
BASE_DATABASE_URL = os.environ.get("RFP_DATABASE_URL")
FAKE_OPENAI_API_KEY = "test-key-not-real"
LOGIN = {"email": "consultant1@example.com", "password": "demo-password"}
SAMPLE_DOCUMENTS = Path(__file__).resolve().parents[1] / "src" / "db" / "sample_documents.csv"
# 가상 고객사 5곳. 팀이 공유하는 파일을 테스트도 그대로 쓴다.
CLIENTS_CSV = Path(__file__).resolve().parents[1] / "data" / "raw" / "clients_profiles.csv"
API_MD = (Path(__file__).resolve().parents[1] / "docs" / "API.md").read_text(encoding="utf-8")
# AsyncPostgresSaver가 만든 테이블. conversation id가 1부터 다시 시작하므로 앞 테스트의 thread(c_1) 기록을 지운다.
CHECKPOINT_TABLES = ["checkpoints", "checkpoint_blobs", "checkpoint_writes"]


@pytest.fixture(autouse=True)
def session_secret(monkeypatch):
    """개발자의 .env와 관계없이 같은 secret으로 cookie를 만든다."""
    monkeypatch.setenv("RFP_SESSION_SECRET", TEST_SESSION_SECRET)


@pytest.fixture(autouse=True)
def fake_openai_api_key(monkeypatch) -> str:
    """개발자의 .env에 실제 key가 있어도 테스트는 쓰지 않는다. 환경변수가 .env보다 우선한다.

    실수로 OpenAI를 호출해도 인증 실패로 끝나 비용이 청구되지 않는다.
    """
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_OPENAI_API_KEY)
    return FAKE_OPENAI_API_KEY


@pytest.fixture
def login_credentials() -> dict[str, str]:
    return LOGIN.copy()


@pytest.fixture(autouse=True)
def instant_answers(monkeypatch):
    """mock 그래프가 status 사이에 기다리지 않게 한다."""
    monkeypatch.setattr("mock_graph.DEFAULT_STATUS_INTERVAL_SECONDS", 0)


@pytest.fixture
def slow_answers(monkeypatch):
    """답변 중인 상태를 확인할 수 있게 답변 하나가 1.4초 걸리게 한다."""
    monkeypatch.setattr("mock_graph.DEFAULT_STATUS_INTERVAL_SECONDS", 0.2)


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
    """서버가 테스트 DB를 쓰게 하고, 테스트가 끝나면 앱 테이블과 checkpoint 테이블을 비운다."""
    monkeypatch.setenv("RFP_DATABASE_URL", test_database_url)
    yield test_database_url
    engine = create_sync_engine(test_database_url)
    try:
        with engine.begin() as connection:
            existing = set(inspect(connection).get_table_names())
            tables = [name for name in [*Base.metadata.tables, *CHECKPOINT_TABLES] if name in existing]
            if tables:
                connection.execute(text(f"TRUNCATE {', '.join(tables)} RESTART IDENTITY CASCADE"))
    finally:
        engine.dispose()


@pytest.fixture
def pdf_dir(tmp_path, monkeypatch) -> Path:
    """비어 있는 임시 PDF 폴더. 서버를 켜거나 명령을 실행하기 전에 RFP_DATA_DIR을 바꿔야 하므로 app_client보다 앞에 적는다."""
    data_dir = tmp_path / "data"
    folder = data_dir / "raw" / "PDF"
    folder.mkdir(parents=True)
    monkeypatch.setenv("RFP_DATA_DIR", str(data_dir))
    return folder


@pytest.fixture
def mock_app_factory() -> Callable[[], FastAPI]:
    """LLM 없이 고정 응답을 주는 그래프(tests/mock_graph.py)로 만든 앱."""
    def create_mock_app() -> FastAPI:
        return create_app(graph_builder=lambda checkpointer, session_factory, settings, retriever: build_mock_graph(checkpointer))

    return create_mock_app


@pytest.fixture
def app_client(database_url, mock_app_factory) -> Iterator[TestClient]:
    """테스트 DB에 연결해 시작한 서버. 질문에는 mock 그래프가 답한다."""
    with TestClient(mock_app_factory()) as client:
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


@pytest.fixture
def new_conversation() -> Callable[[TestClient], str]:
    def new_conversation(client: TestClient) -> str:
        response = client.post("/api/conversations")
        assert response.status_code == 201
        return response.json()["conversation_id"]

    return new_conversation


@pytest.fixture
def ask() -> Callable[[TestClient, str, str], list[tuple[str, dict]]]:
    """질문을 보내고 stream이 끝날 때까지 받은 (event, data) 목록을 돌려준다."""

    def ask(client: TestClient, conversation_id: str, content: str) -> list[tuple[str, dict]]:
        response = client.post(f"/api/conversations/{conversation_id}/messages", json={"content": content})
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/event-stream")
        return [(e, json.loads(d)) for e, d in re.findall(r"^event: (.+)\ndata: (.+)$", response.text, re.MULTILINE)]

    return ask


@pytest.fixture
def documented_example() -> Callable[[int, str, str], str]:
    """docs/API.md의 `## {number}.` 절에서 start 다음에 처음 나오는 language 예시를 돌려주는 함수."""

    def documented_example(number: int, start: str, language: str) -> str:
        section = re.split(r"^## ", API_MD.split(f"\n## {number}. ")[1], flags=re.MULTILINE)[0]
        return re.search(rf"```{language}\n(.*?)```", section.split(start)[1], re.DOTALL)[1]

    return documented_example


@pytest.fixture
def load_documents() -> Callable[[Path], int]:
    """python -m src load-documents --file <path>를 실행하고 종료 코드를 돌려주는 함수."""

    def load_documents(path: Path) -> int:
        return main(["load-documents", "--file", str(path)])

    return load_documents


@pytest.fixture
def wait_until() -> Callable[[Callable[[], bool]], None]:
    def wait_until(condition: Callable[[], bool], timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while not condition():
            assert time.monotonic() < deadline, "조건이 시간 안에 만족되지 않았습니다."
            time.sleep(0.01)

    return wait_until


@pytest.fixture
def sample_documents(app_client, load_documents) -> None:
    """가상 공고 4건(R923, R931, R947, R952)을 적재한다."""
    assert load_documents(SAMPLE_DOCUMENTS) == 0


@pytest.fixture
def load_clients() -> Callable[[Path], int]:
    """python -m src load-clients --file <path>를 실행하고 종료 코드를 돌려주는 함수."""

    def load_clients(path: Path) -> int:
        return main(["load-clients", "--file", str(path)])

    return load_clients


@pytest.fixture
def sample_clients(app_client, load_clients) -> None:
    """가상 고객사 5곳(C001 ~ C005, data/raw/clients_profiles.csv)을 적재한다."""
    assert load_clients(CLIENTS_CSV) == 0


@pytest.fixture
def with_sessions(database_url) -> Callable:
    """work(session_factory) coroutine을 테스트 DB에 연결해 실행하고 결과를 돌려주는 함수."""

    def with_sessions(work):
        async def run():
            engine = create_engine(database_url)
            try:
                return await work(create_session_factory(engine))
            finally:
                await engine.dispose()

        return asyncio.run(run())

    return with_sessions
