"""구조 청크를 Chroma에 최초 색인한다. --openai는 유료이며 동일 색인은 재사용한다."""

import argparse
import hashlib
from contextlib import contextmanager
from pathlib import Path

from src.chunking.embedding_input import read_chunks
from src.config import ConfigurationError, load_settings
from src.embeddings.rfp_demo import DemoEmbeddings
from src.utils.rfp_documents import document_aliases, structure_documents
from src.vectorstore import chroma


@contextmanager
def prepare_index(settings, use_openai, source_hash, count):
    model = settings.embedding.model if use_openai else "DemoEmbeddings"
    spec = chroma.IndexSpec(settings.vectorstore.collection_name, model, source_hash, count,
                            "openai" if use_openai else "demo")
    if use_openai:
        from src.embeddings.rfp_openai import create_embeddings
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structure", type=Path)
    parser.add_argument("--openai", action="store_true")
    args = parser.parse_args()
    try:
        settings = load_settings()
        path = args.structure or settings.data_dir / "processed/structure_chunks.jsonl"
        rows, digest = read_structure(path)
        chunks = structure_documents(rows)
        document_aliases((r["doc_id"], r.get("duplicate_doc_ids", [])) for r in rows)
        with prepare_index(settings, args.openai, digest, len(chunks)) as (client, spec, embeddings):
            created = chroma.index_documents(client, spec, chunks, embeddings)
    except (ConfigurationError, chroma.IndexUnavailable, FileNotFoundError) as exc:
        parser.error(str(exc))
    print("색인 완료" if created else "기존 색인 재사용", spec.name, len(chunks))


if __name__ == "__main__":
    main()
