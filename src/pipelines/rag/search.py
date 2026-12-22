"""저장된 Chroma 색인에서 입력한 질문의 검색 결과를 표시한다."""

import argparse
import asyncio
from pathlib import Path

from src.config import ConfigurationError, load_settings
from src.chunking.embedding_input import read_structure
from src.retrieval.chroma_retriever import ChromaRetriever
from src.retrieval.context import format_context
from src.retrieval.filters import filter_doc_ids
from src.vectorstore import chroma
from src.vectorstore.documents import document_aliases, structure_documents
from src.vectorstore.index import add_embedding_options, prepare_index, uses_configured_embeddings


def main():
    asyncio.run(_run())


async def _run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?")
    parser.add_argument("--structure", type=Path)
    add_embedding_options(parser)
    parser.add_argument("--agency")
    parser.add_argument("--title")
    parser.add_argument("-k", "--k", type=int, choices=range(1, 21))
    parser.add_argument("--preview", action="store_true", help="색인 없이 첫 3개 청크 확인")
    args = parser.parse_args()
    try:
        settings = load_settings()
    except ConfigurationError as exc:
        parser.error(str(exc))
    structure_path = args.structure or settings.data_dir / "processed/structure_chunks.jsonl"
    if not structure_path.is_file():
        parser.error(f"구조 청크 파일이 없습니다: {structure_path}")
    rows, source_hash = read_structure(structure_path)
    chunks = structure_documents(rows, settings.chunking.method)
    if args.preview:
        for chunk in chunks[:3]:
            print(chunk.metadata, chunk.page_content)
        return

    aliases = document_aliases((r["doc_id"], r.get("duplicate_doc_ids", [])) for r in rows)
    try:
        use_configured = uses_configured_embeddings(args, settings)
        with prepare_index(settings, use_configured, source_hash, len(chunks)) as (client, spec, embeddings):
            store = chroma.open_store(client, spec, embeddings)
            await _search(store, settings, args, chunks, aliases)
    except (ConfigurationError, chroma.IndexUnavailable) as exc:
        parser.error(str(exc))


async def _search(store, settings, args, chunks, aliases):
    k = args.k if args.k is not None else settings.retrieval.top_k
    retriever = ChromaRetriever(store, aliases)
    documents = {c.metadata["doc_id"]: c.metadata for c in chunks}
    doc_ids = filter_doc_ids(
        documents, threshold=settings.retrieval.metadata_similarity_threshold,
        agency=args.agency, title=args.title,
    )
    while True:
        question = args.question if args.question is not None else input("질문 (Enter로 종료) > ")
        if not question.strip():
            break
        hits = await retriever.retrieve(question, doc_ids=doc_ids, top_k=k)
        print(format_context(hits, documents) or "필터에 맞는 문서가 없습니다.")
        if args.question is not None:
            break


if __name__ == "__main__":
    main()
