"""설정 파일의 [embedding]에 따라 OpenAI API 또는 로컬 임베딩 서버(OpenAI 호환)에 연결한다."""

from langchain_openai import OpenAIEmbeddings

from src.config import ConfigurationError, EmbeddingConfig


def create_embeddings(
    config: EmbeddingConfig,
    openai_api_key: str | None,
    local_base_url: str | None,
) -> OpenAIEmbeddings:
    """provider에 필요한 값이 없으면 ConfigurationError. 검색 색인을 만들 때와 열 때 같은 함수를 쓴다."""
    if config.provider == "openai":
        if not openai_api_key or not openai_api_key.strip():
            raise ConfigurationError("임베딩 provider가 openai이면 OPENAI_API_KEY가 필요합니다. .env에 넣으세요.")
        return OpenAIEmbeddings(model=config.model, api_key=openai_api_key)
    if not local_base_url:
        raise ConfigurationError("임베딩 provider가 local이면 RFP_LOCAL_EMBEDDING_BASE_URL이 필요합니다. .env에 넣으세요.")
    return OpenAIEmbeddings(
        model=config.model,
        api_key="EMPTY",  # 로컬 서버에는 진짜 key를 보내지 않는다
        base_url=local_base_url,
        # True면 글을 tiktoken 토큰 번호로 바꿔 보낸다. OpenAI 호환 서버 중에는 이 형식을 받지 않는 곳이 있다.
        check_embedding_ctx_length=False,
    )
