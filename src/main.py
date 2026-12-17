"""FastAPI 앱의 진입점. 실행: uvicorn src.main:app --port 8080"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.api.router import router
from src.config import ConfigurationError, load_settings
from src.db.database import check_connection, create_engine, create_session_factory
from src.exceptions import register_exception_handlers


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = load_settings()
    if settings.database_url is None:
        raise ConfigurationError("RFP_DATABASE_URL이 없습니다. .env.example을 참고해 설정하세요.")
    engine = create_engine(settings.database_url)
    try:
        await check_connection(engine)
        app.state.session_factory = create_session_factory(engine)
        yield
    finally:
        await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(title="RFP Insight", lifespan=lifespan)
    register_exception_handlers(app)
    app.include_router(router)
    return app


app = create_app()
