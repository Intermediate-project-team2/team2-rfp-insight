from langchain_openai import OpenAIEmbeddings

from src.config import ConfigurationError, EmbeddingConfig


def create_embeddings(
    config: EmbeddingConfig,
    openai_api_key: str | None,
) -> OpenAIEmbeddings:
    if not openai_api_key or not openai_api_key.strip():
        raise ConfigurationError("--openai를 사용하려면 OPENAI_API_KEY를 설정하세요.")
    return OpenAIEmbeddings(model=config.model, api_key=openai_api_key)
