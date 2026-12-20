"""구조 청크를 메모리 Chroma에 색인하고 입력한 질문의 검색 결과를 표시한다."""

import argparse
from pathlib import Path

from src.chunking.embedding_input import read_chunks
from src.embeddings.rfp_demo import DemoEmbeddings
from src.pipelines.rfp_settings import STRUCTURE_PATH, default_top_k
from src.retrieval.rfp_search import format_context, get_retriever
from src.utils.rfp_documents import structure_documents


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?")
    parser.add_argument("--structure", type=Path, default=STRUCTURE_PATH)
    parser.add_argument("--openai", action="store_true", help="실제 유료 임베딩 사용")
    parser.add_argument("--agency")
    parser.add_argument("--title")
    parser.add_argument("-k", "--k", type=int, choices=range(1, 21), default=default_top_k())
    parser.add_argument("--preview", action="store_true", help="색인 없이 첫 3개 청크 확인")
    args = parser.parse_args()
    if not args.structure.is_file():
        parser.error(f"구조 청크 파일이 없습니다: {args.structure}")
    chunks = structure_documents(read_chunks(args.structure))
    if args.preview:
        for chunk in chunks[:3]:
            print(chunk.metadata, chunk.page_content)
        return

    from src.vectorstore.memory import build_store

    store = build_store(chunks, None if args.openai else DemoEmbeddings())
    retriever = get_retriever(store, args.k, args.agency, args.title)
    while True:
        question = args.question if args.question is not None else input("질문 (Enter로 종료) > ")
        if not question.strip():
            break
        print(format_context(retriever.invoke(question)) or "필터에 맞는 문서가 없습니다.")
        if args.question is not None:
            break


if __name__ == "__main__":
    main()
