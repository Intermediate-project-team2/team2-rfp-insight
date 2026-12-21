"""구조 청크를 Chroma에 최초 색인한다. --openai, --configs-provider는 실제 임베딩(유료일 수 있음)이며 동일 색인은 재사용한다."""

import argparse
from contextlib import contextmanager
from pathlib import Path

# read_structure는 서버도 쓰므로 chunking으로 옮겼다. 기존 import(from src.pipelines.rfp_index import read_structure)도 그대로 된다.
from src.chunking.embedding_input import read_structure
from src.config import ConfigurationError, load_settings
from src.embeddings.rfp_demo import DemoEmbeddings
from src.utils.rfp_documents import document_aliases, structure_documents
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


@contextmanager
def prepare_index(settings, use_configured, source_hash, count):
    """use_configured가 참이면 설정 파일의 [embedding]으로, 거짓이면 DemoEmbeddings로 색인 이름과 임베딩을 정한다."""
    if use_configured:
        from src.embeddings.rfp_openai import create_embeddings
        from src.retrieval.factory import index_spec

        # 서버가 여는 색인(src/retrieval/factory.py)과 같은 이름이 된다.
        spec = index_spec(settings, source_hash, count)
        embeddings = create_embeddings(settings.embedding, settings.openai_api_key, settings.local_embedding_base_url)
    else:
        spec = chroma.IndexSpec(settings.vectorstore.collection_name, "DemoEmbeddings", source_hash, count, "demo")
        embeddings = DemoEmbeddings()
    client = chroma.create_client(settings.chroma_host or "localhost", settings.chroma_port)
    try:
        yield client, spec, embeddings
    finally:
        client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structure", type=Path)
    add_embedding_options(parser)
    args = parser.parse_args()
    try:
        settings = load_settings()
        use_configured = uses_configured_embeddings(args, settings)
        path = args.structure or settings.data_dir / "processed/structure_chunks.jsonl"
        rows, digest = read_structure(path)
        chunks = structure_documents(rows)
        document_aliases((r["doc_id"], r.get("duplicate_doc_ids", [])) for r in rows)
        with prepare_index(settings, use_configured, digest, len(chunks)) as (client, spec, embeddings):
            created = chroma.index_documents(client, spec, chunks, embeddings)
    except (ConfigurationError, chroma.IndexUnavailable, FileNotFoundError) as exc:
        parser.error(str(exc))
    print("색인 완료" if created else "기존 색인 재사용", spec.name, len(chunks))


if __name__ == "__main__":
    main()
