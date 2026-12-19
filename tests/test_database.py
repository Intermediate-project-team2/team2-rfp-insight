"""PostgreSQL 연결(docs/BACKLOG.md 1단계). RFP_DATABASE_URL이 있을 때만 테스트 DB에서 실행한다."""

import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from src.config import load_settings
from src.db.database import create_engine, create_session_factory
from src.main import create_app


def test_session_runs_a_query(database_url):
    async def run():
        engine = create_engine(database_url)
        try:
            async with create_session_factory(engine)() as session:
                return await session.scalar(text("SELECT 1"))
        finally:
            await engine.dispose()

    assert asyncio.run(run()) == 1


def test_server_starts_with_database(database_url):
    with TestClient(create_app()) as client:
        assert client.get("/api/health").status_code == 200


def test_server_keeps_settings_for_later_use(database_url):
    with TestClient(create_app()) as client:
        assert client.app.state.settings.retrieval == load_settings().retrieval


def test_server_does_not_start_when_database_is_unreachable(monkeypatch):
    monkeypatch.setenv("RFP_DATABASE_URL", "postgresql+psycopg://rfp:rfp@localhost:1/rfp_insight")
    with pytest.raises(Exception, match="connection"):
        with TestClient(create_app()):
            pass
