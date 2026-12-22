"""색인과 검색이 함께 쓰는 준비 단계: 청크 파일 읽기와 Chroma 연결·임베딩 선택."""

import hashlib
from contextlib import contextmanager

from src.chunking.embedding_input import read_chunks
from src.embeddings.demo_embeddings import DemoEmbeddings
from src.vectorstore import chroma


@contextmanager
def prepare_index(settings, use_openai, source_hash, count):
    model = settings.embedding.model if use_openai else "DemoEmbeddings"
    spec = chroma.IndexSpec(settings.vectorstore.collection_name, model, source_hash, count,
                            "openai" if use_openai else "demo", settings.chunking.method)
    if use_openai:
        from src.embeddings.openai_embeddings import create_embeddings
        embeddings = create_embeddings(settings.embedding, settings.openai_api_key)
    else:
        embeddings = DemoEmbeddings()
    client = chroma.create_client(settings.chroma_host or "localhost", settings.chroma_port)
    try:
        yield client, spec, embeddings
    finally:
        client.close()


def read_structure(path):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    rows = read_chunks(path)
    with path.open("rb") as stream:
        if digest != hashlib.file_digest(stream, "sha256").hexdigest():
            raise ValueError("읽는 동안 청크 파일이 변경되었습니다.")
    return rows, digest
