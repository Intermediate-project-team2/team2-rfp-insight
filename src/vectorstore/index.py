"""색인과 검색이 함께 쓰는 준비 단계: 임베딩 옵션, 색인 이름, Chroma 연결·임베딩 선택.

청크 파일 읽기(read_structure)는 서버도 쓰므로 src/chunking/embedding_input.py에 있다.
"""

from contextlib import contextmanager

from src.config import ConfigurationError, Settings
from src.embeddings.demo_embeddings import DemoEmbeddings
from src.vectorstore import chroma


def add_embedding_options(parser):
    """둘 다 없으면 무료 DemoEmbeddings로 실행한다. 색인, 검색 확인, 검색 평가 CLI가 같은 옵션을 쓴다."""
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--openai", action="store_true",
                       help="실제 유료 OpenAI 임베딩 사용. 설정 파일의 [embedding] provider가 openai여야 한다")
    group.add_argument("--configs-provider", action="store_true",
                       help="설정 파일의 [embedding] provider(openai 또는 local)로 실제 임베딩 사용")


def uses_configured_embeddings(args, settings) -> bool:
    """--openai는 예전 명령을 그대로 쓰기 위한 옵션이므로, provider가 openai일 때만 받는다."""
    if args.openai and settings.embedding.provider != "openai":
        raise ConfigurationError(
            f"--openai는 [embedding] provider가 openai일 때만 쓸 수 있습니다(지금은 {settings.embedding.provider}). "
            "--configs-provider를 쓰세요."
        )
    return args.openai or args.configs_provider


def index_spec(settings: Settings, source_sha256: str, chunk_count: int) -> chroma.IndexSpec:
    """설정 파일의 [embedding]과 청크 파일로 색인 이름을 정한다. 색인 CLI와 서버(src/retrieval/factory.py)가 같은 이름을 만든다."""
    return chroma.IndexSpec(
        settings.vectorstore.collection_name,
        settings.embedding.model,
        source_sha256,
        chunk_count,
        settings.embedding.provider,
        settings.chunking.method,
    )


@contextmanager
def prepare_index(settings, use_configured, source_hash, count):
    """use_configured가 참이면 설정 파일의 [embedding]으로, 거짓이면 DemoEmbeddings로 색인 이름과 임베딩을 정한다."""
    if use_configured:
        from src.embeddings.openai_embeddings import create_embeddings

        spec = index_spec(settings, source_hash, count)
        embeddings = create_embeddings(settings.embedding, settings.openai_api_key, settings.local_embedding_base_url)
    else:
        spec = chroma.IndexSpec(settings.vectorstore.collection_name, "DemoEmbeddings", source_hash, count,
                                "demo", settings.chunking.method)
        embeddings = DemoEmbeddings()
    client = chroma.create_client(settings.chroma_host or "localhost", settings.chroma_port)
    try:
        yield client, spec, embeddings
    finally:
        client.close()
