"""FastAPI 앱의 진입점. 실행: uvicorn src.main:app --port 8080"""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph.state import CompiledStateGraph
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.agents.graph import build_graph
from src.agents.nodes import kst_today
from src.agents.tools import build_tools
from src.api.router import router
from src.config import ConfigurationError, Settings, load_settings
from src.db.database import check_connection, create_checkpointer_pool, create_engine, create_session_factory
from src.db.migrate import upgrade_to_head
from src.exceptions import register_exception_handlers
from src.llm.client import create_llm
from src.retrieval.contract import Retriever
from src.retrieval.sample_retriever import SampleRetriever
from src.services.chat_service import ChatService

logger = logging.getLogger(__name__)

# cookie 서명을 추측할 수 없을 만큼 길어야 한다. secrets.token_urlsafe(32)는 43자.
MIN_SESSION_SECRET_LENGTH = 32

# compose.yaml의 api healthcheck가 부르는 주소. 10초마다 부르므로 성공한 기록은 접속 log에 남기지 않는다.
DOCKER_HEALTHCHECK_PATH = "/api/health?source=docker-healthcheck"


class SkipDockerHealthCheck(logging.Filter):
    """compose의 healthcheck가 성공한 기록만 뺀다. 직접 부른 /api/health와 실패한 healthcheck는 남긴다."""

    def filter(self, record: logging.LogRecord) -> bool:
        # uvicorn 접속 log의 args: (client 주소, method, query를 포함한 path, HTTP 버전, status code)
        args = record.args
        healthcheck = isinstance(args, tuple) and len(args) == 5 and args[2] == DOCKER_HEALTHCHECK_PATH
        return not (healthcheck and args[4] == 200)


# 같은 객체는 한 번만 붙으므로 lifespan이 여러 번 실행돼도 filter가 늘지 않는다.
skip_docker_healthcheck = SkipDockerHealthCheck()


GraphBuilder = Callable[[BaseCheckpointSaver, async_sessionmaker[AsyncSession], Settings, Retriever], CompiledStateGraph]


def build_agent_graph(
    checkpointer: BaseCheckpointSaver,
    session_factory: async_sessionmaker[AsyncSession],
    settings: Settings,
    retriever: Retriever,
    llm: BaseChatModel | None = None,
    today: Callable[[], date] = kst_today,
) -> CompiledStateGraph:
    """질문에 답하는 그래프. llm을 주지 않으면 설정 파일의 [llm]에 따라 OpenAI API 또는 로컬 모델에 연결한다.

    retriever는 lifespan이 고른다(Chroma 색인 또는 가상 공고). 평가 실행기도 같은 함수에 검색기를 넘겨 서버와 같은 그래프를 만든다.
    today는 지시문과 고객사 도구가 쓰는 오늘 날짜다. 서버는 바꾸지 않고, evaluation/agent/agent_run.py가 문항의 as_of_date로 고정한다.
    """
    if llm is None:
        llm = create_llm(settings.llm, settings.openai_api_key, settings.local_llm_base_url)
    tools = build_tools(
        session_factory,
        retriever,
        top_k=settings.retrieval.top_k,
        min_name_similarity=settings.document_search.min_name_similarity,
        today=today,
    )
    return build_graph(checkpointer, llm, tools, today)


@asynccontextmanager
async def lifespan(app: FastAPI, graph_builder: GraphBuilder) -> AsyncIterator[None]:
    settings = load_settings()
    logging.basicConfig(level=settings.log_level)
    # 접속 log는 uvicorn이 따로 설정하므로 RFP_LOG_LEVEL이 적용되지 않는다.
    logging.getLogger("uvicorn.access").addFilter(skip_docker_healthcheck)
    if settings.database_url is None:
        raise ConfigurationError("RFP_DATABASE_URL이 없습니다. .env.example을 참고해 설정하세요.")
    if not settings.data_dir.is_dir():
        raise ConfigurationError("RFP_DATA_DIR에 해당하는 디렉터리가 없습니다.")
    if settings.session_secret is None or len(settings.session_secret) < MIN_SESSION_SECRET_LENGTH:
        raise ConfigurationError(
            f"RFP_SESSION_SECRET이 없거나 {MIN_SESSION_SECRET_LENGTH}자보다 짧습니다. .env.example을 참고해 설정하세요."
        )
    logger.info(
        "설정: log_level=%s, data_dir=%s, config_file=%s, top_k=%d, max_question_length=%d, "
        "llm=%s/%s, llm_timeout_seconds=%d, llm_max_retries=%d, min_name_similarity=%s",
        settings.log_level,
        settings.data_dir,
        settings.config_file.name,
        settings.retrieval.top_k,
        settings.max_question_length,
        settings.llm.provider,
        settings.llm.model,
        settings.llm.timeout_seconds,
        settings.llm.max_retries,
        settings.document_search.min_name_similarity,
    )
    engine = create_engine(settings.database_url)
    app.state.chroma_client = None
    try:
        await check_connection(engine)
        await upgrade_to_head(engine)
        # 설정은 여기서 한 번만 읽는다. 이후 코드는 app.state.settings에서 필요한 값만 인자로 받는다.
        app.state.settings = settings
        # Compose에서는 chroma 호스트를 지정한다. 호스트가 있으면 이미 만든 색인으로 검색하고, 없으면 가상 공고로 검색한다.
        retriever: Retriever
        if settings.chroma_host:
            from src.retrieval.factory import create_retriever
            from src.vectorstore.chroma import create_client
            app.state.chroma_client = create_client(settings.chroma_host, settings.chroma_port)
            # 색인이 없거나 청크 파일과 맞지 않으면 여기서 서버가 시작하지 않는다. 가상 공고로 바꿔 답하지 않는다.
            retriever = create_retriever(settings, app.state.chroma_client)
        else:
            if settings.reranking is not None:
                raise ConfigurationError("CE 검색에는 RFP_CHROMA_HOST가 필요합니다. 가상 공고로 대체하지 않습니다.")
            if settings.hybrid is not None:
                raise ConfigurationError("하이브리드 검색에는 RFP_CHROMA_HOST가 필요합니다. 가상 공고로 대체하지 않습니다.")
            logger.warning("RFP_CHROMA_HOST가 없어 가상 공고(src/retrieval/sample_chunks.jsonl)로 검색합니다.")
            retriever = SampleRetriever()
        session_factory = create_session_factory(engine)
        app.state.session_factory = session_factory
        async with create_checkpointer_pool(settings.database_url) as checkpointer_pool:
            checkpointer = AsyncPostgresSaver(checkpointer_pool)
            # checkpoint 테이블은 Alembic이 아니라 라이브러리가 만들고 버전을 관리한다.
            await checkpointer.setup()
            # 설정에 필요한 key나 주소가 없으면 여기서 ConfigurationError로 서버가 시작하지 않는다.
            chat_service = ChatService(session_factory, graph_builder(checkpointer, session_factory, settings, retriever))
            app.state.chat_service = chat_service
            try:
                yield
            finally:
                # pool을 닫기 전에 실행 중인 답변을 멈춘다.
                await chat_service.close()
    finally:
        if app.state.chroma_client is not None:
            app.state.chroma_client.close()
        await engine.dispose()


def create_app(graph_builder: GraphBuilder = build_agent_graph) -> FastAPI:
    """graph_builder는 테스트에서 가짜 LLM이나 다른 그래프를 넣을 때만 바꾼다."""
    app = FastAPI(title="RFP Insight", lifespan=lambda app: lifespan(app, graph_builder))
    register_exception_handlers(app)
    app.include_router(router)
    return app


app = create_app()
