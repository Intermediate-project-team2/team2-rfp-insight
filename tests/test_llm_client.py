"""설정에 따라 OpenAI API 또는 로컬 모델에 연결한다. 실제 요청은 보내지 않는다."""

import pytest

from src.config import ConfigurationError, LLMConfig
from src.llm.client import create_llm

OPENAI = LLMConfig(provider="openai", model="test-model", timeout_seconds=7, max_retries=1)
LOCAL = LLMConfig(provider="local", model="test-local-model", timeout_seconds=7, max_retries=1)


def test_openai_uses_configured_key_model_and_limits():
    llm = create_llm(OPENAI, openai_api_key="example-key", local_base_url=None)
    assert llm.model_name == "test-model"
    assert llm.openai_api_key.get_secret_value() == "example-key"
    assert llm.openai_api_base is None
    assert llm.request_timeout == 7
    assert llm.max_retries == 1


def test_openai_ignores_local_base_url():
    llm = create_llm(OPENAI, openai_api_key="example-key", local_base_url="http://localhost:8000/v1")
    assert llm.openai_api_base is None


def test_openai_without_key_is_rejected():
    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        create_llm(OPENAI, openai_api_key=None, local_base_url=None)


def test_local_never_receives_the_openai_key():
    llm = create_llm(LOCAL, openai_api_key="example-key", local_base_url="http://localhost:8000/v1")
    assert llm.model_name == "test-local-model"
    assert llm.openai_api_key.get_secret_value() == "EMPTY"
    assert llm.openai_api_base == "http://localhost:8000/v1"


def test_local_without_base_url_is_rejected():
    with pytest.raises(ConfigurationError, match="RFP_LOCAL_LLM_BASE_URL"):
        create_llm(LOCAL, openai_api_key="example-key", local_base_url=None)
