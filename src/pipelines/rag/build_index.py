"""구조 청크를 Chroma에 최초 색인한다. --openai, --configs-provider는 실제 임베딩(유료일 수 있음)이며 동일 색인은 재사용한다."""

import argparse
from pathlib import Path

from src.chunking.embedding_input import read_structure
from src.config import ConfigurationError, load_settings
from src.vectorstore import chroma
from src.vectorstore.documents import document_aliases, structure_documents
from src.vectorstore.index import add_embedding_options, prepare_index, uses_configured_embeddings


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
        chunks = structure_documents(rows, settings.chunking.method)
        document_aliases((r["doc_id"], r.get("duplicate_doc_ids", [])) for r in rows)
        with prepare_index(settings, use_configured, digest, len(chunks)) as (client, spec, embeddings):
            created = chroma.index_documents(client, spec, chunks, embeddings)
    except (ConfigurationError, chroma.IndexUnavailable, FileNotFoundError) as exc:
        parser.error(str(exc))
    print("색인 완료" if created else "기존 색인 재사용", spec.name, len(chunks))


if __name__ == "__main__":
    main()
