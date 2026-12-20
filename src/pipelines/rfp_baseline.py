"""구조 청크를 메모리 Chroma에 색인하고 입력한 질문의 검색 결과를 표시한다."""

import argparse
import asyncio
from pathlib import Path

from src.chunking.embedding_input import read_chunks
from src.config import ConfigurationError, load_settings
from src.embeddings.rfp_demo import DemoEmbeddings
from src.retrieval.chroma import ChromaRetriever
from src.retrieval.rfp_search import filter_doc_ids, format_context
from src.utils.rfp_documents import document_aliases, structure_documents


def main():
    asyncio.run(_run())


async def _run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?")
    parser.add_argument("--structure", type=Path)
    parser.add_argument("--openai", action="store_true", help="실제 유료 임베딩 사용")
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
    rows = read_chunks(structure_path)
    chunks = structure_documents(rows)
    if args.preview:
        for chunk in chunks[:3]:
            print(chunk.metadata, chunk.page_content)
        return

    aliases = document_aliases((r["doc_id"], r.get("duplicate_doc_ids", [])) for r in rows)
    from src.vectorstore.memory import build_store

    if args.openai:
        from src.embeddings.rfp_openai import create_embeddings

        try:
            embeddings = create_embeddings(settings.embedding, settings.openai_api_key)
        except ConfigurationError as exc:
            parser.error(str(exc))
    else:
        embeddings = DemoEmbeddings()
    store = build_store(chunks, embeddings)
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
