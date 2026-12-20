"""FastAPI 앱의 진입점. 실행: uvicorn src.main:app --port 8080"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from src.api.router import router
from src.config import ConfigurationError, load_settings
from src.db.database import check_connection, create_engine, create_session_factory
from src.db.migrate import upgrade_to_head
from src.exceptions import register_exception_handlers
from src.services.chat_service import ChatService

logger = logging.getLogger(__name__)

# cookie 서명을 추측할 수 없을 만큼 길어야 한다. secrets.token_urlsafe(32)는 43자.
MIN_SESSION_SECRET_LENGTH = 32


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = load_settings()
    logging.basicConfig(level=settings.log_level)
    if settings.database_url is None:
        raise ConfigurationError("RFP_DATABASE_URL이 없습니다. .env.example을 참고해 설정하세요.")
    if not settings.data_dir.is_dir():
        raise ConfigurationError("RFP_DATA_DIR에 해당하는 디렉터리가 없습니다.")
    if settings.session_secret is None or len(settings.session_secret) < MIN_SESSION_SECRET_LENGTH:
        raise ConfigurationError(
            f"RFP_SESSION_SECRET이 없거나 {MIN_SESSION_SECRET_LENGTH}자보다 짧습니다. .env.example을 참고해 설정하세요."
        )
    logger.info(
        "설정: log_level=%s, data_dir=%s, config_file=%s, top_k=%d",
        settings.log_level,
        settings.data_dir,
        settings.config_file.name,
        settings.retrieval.top_k,
    )
    engine = create_engine(settings.database_url)
    app.state.chroma_client = None
    try:
        await check_connection(engine)
        await upgrade_to_head(engine)
        # 설정은 여기서 한 번만 읽는다. 이후 코드는 app.state.settings에서 필요한 값만 인자로 받는다.
        app.state.settings = settings
        # Compose에서는 chroma 호스트를 지정한다. 검색 색인은 서버 시작과 독립적이다.
        if settings.chroma_host:
            from src.vectorstore.chroma import create_client
            app.state.chroma_client = create_client(settings.chroma_host, settings.chroma_port)
        session_factory = create_session_factory(engine)
        app.state.session_factory = session_factory
        app.state.chat_service = ChatService(session_factory)
        yield
    finally:
        if app.state.chroma_client is not None:
            app.state.chroma_client.close()
        await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(title="RFP Insight", lifespan=lifespan)
    register_exception_handlers(app)
    app.include_router(router)
    return app


app = create_app()
