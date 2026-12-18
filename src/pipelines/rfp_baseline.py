import argparse
import os
from dotenv import load_dotenv
from src.utils.rfp_documents import load_documents
from src.chunking.recursive import split_documents
from src.embeddings.rfp_demo import DemoEmbeddings
from src.vectorstore.memory import build_store
from src.retrieval.rfp_search import get_retriever, format_context
from src.pipelines.rfp_settings import CHUNK_SIZE, CHUNK_OVERLAP, TOP_K


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("question", nargs="?")
    parser.add_argument("--data", default="data/processed/rfp_sample.jsonl")
    parser.add_argument("--openai", action="store_true")
    parser.add_argument("--agency")
    parser.add_argument("--title")
    parser.add_argument("--size", type=int, default=CHUNK_SIZE)
    parser.add_argument("--overlap", type=int, default=CHUNK_OVERLAP)
    parser.add_argument("-k", type=int, default=TOP_K)
    parser.add_argument("--eval", metavar="JSONL")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if args.k < 1:
        parser.error("k는 1 이상이어야 합니다.")
    docs = load_documents(args.data)
    chunks = split_documents(docs, args.size, args.overlap)
    print(f"본문이 있는 페이지 {len(docs)}개 → 청크 {len(chunks)}개")
    if args.preview:
        for chunk in chunks[:3]:
            print(chunk.metadata, chunk.page_content)
        return

    if args.openai:
        load_dotenv()
        if not os.getenv("OPENAI_API_KEY"):
            parser.error(".env에 OPENAI_API_KEY를 설정하세요.")
        print("OpenAI 임베딩 사용")
        store = build_store(chunks)
    else:
        print("로컬 테스트 모드 · 문자 일치 기반")
        store = build_store(chunks, DemoEmbeddings())

    if args.eval:
        from evaluation.rfp_metrics import evaluate
        for filtered in (False, True):
            print("평가 파일의 필터 적용" if filtered else "기본 검색")
            evaluate(store, args.eval, args.k, filtered)
        return

    base_retriever = get_retriever(store, args.k, args.agency, args.title)
    while True:
        question = args.question if args.question is not None else input("질문 (Enter로 종료) > ")
        if not question.strip():
            break
        results = base_retriever.invoke(question)
        print(format_context(results) or "필터에 맞는 문서가 없습니다.")
        if args.question is not None:
            break


if __name__ == "__main__":
    main()
