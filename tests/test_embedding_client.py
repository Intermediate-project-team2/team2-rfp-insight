"""설정에 따라 OpenAI API 또는 로컬 임베딩 서버에 연결한다. 실제 요청은 보내지 않는다."""

import pytest

from src.config import ConfigurationError, EmbeddingConfig
from src.embeddings.openai_embeddings import create_embeddings

OPENAI = EmbeddingConfig(provider="openai", model="test-model")
LOCAL = EmbeddingConfig(provider="local", model="test-local-model")


def test_openai_uses_configured_key_and_model():
    embeddings = create_embeddings(OPENAI, openai_api_key="example-key", local_base_url=None)
    assert embeddings.model == "test-model"
    assert embeddings.openai_api_key.get_secret_value() == "example-key"
    assert embeddings.openai_api_base is None


def test_openai_ignores_local_base_url():
    embeddings = create_embeddings(OPENAI, openai_api_key="example-key", local_base_url="http://localhost:8001/v1")
    assert embeddings.openai_api_base is None


@pytest.mark.parametrize("key", [None, "", "   "])
def test_openai_without_key_is_rejected(key):
    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        create_embeddings(OPENAI, openai_api_key=key, local_base_url=None)


def test_local_never_receives_the_openai_key():
    embeddings = create_embeddings(LOCAL, openai_api_key="example-key", local_base_url="http://localhost:8001/v1")
    assert embeddings.model == "test-local-model"
    assert embeddings.openai_api_key.get_secret_value() == "EMPTY"
    assert embeddings.openai_api_base == "http://localhost:8001/v1"
    # 토큰 번호가 아니라 글 그대로 보낸다.
    assert embeddings.check_embedding_ctx_length is False


def test_local_without_base_url_is_rejected():
    with pytest.raises(ConfigurationError, match="RFP_LOCAL_EMBEDDING_BASE_URL"):
        create_embeddings(LOCAL, openai_api_key="example-key", local_base_url=None)
