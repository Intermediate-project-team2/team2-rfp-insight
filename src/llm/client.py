from langchain_openai import ChatOpenAI

from src.config import ConfigurationError, LLMConfig


def create_llm(
    config: LLMConfig,
    openai_api_key: str | None,
    local_base_url: str | None,
) -> ChatOpenAI:
    """설정 파일의 [llm]에 따라 OpenAI API 또는 로컬 모델에 연결한다."""

    if config.provider == "openai":
        if openai_api_key is None:
            raise ConfigurationError("OPENAI_API_KEY가 없습니다. .env에 넣으세요.")
        api_key = openai_api_key
        base_url = None  # None이면 OpenAI 주소로 연결한다
    else:
        if local_base_url is None:
            raise ConfigurationError("RFP_LOCAL_LLM_BASE_URL이 없습니다. .env에 넣으세요.")
        api_key = "EMPTY"  # 로컬 모델에는 진짜 key를 보내지 않는다
        base_url = local_base_url

    return ChatOpenAI(
        model=config.model,
        api_key=api_key,
        base_url=base_url,
        timeout=config.timeout_seconds,
        max_retries=config.max_retries,
    )
