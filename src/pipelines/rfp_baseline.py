import argparse
import os
from datetime import datetime
from functools import partial
from pathlib import Path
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
    parser.add_argument("--eval", metavar="JSONL|v1")
    parser.add_argument("--eval-output", type=Path, help="평가 결과를 저장할 새 폴더")
    parser.add_argument("--comparable-qid", action="append", default=[],
                        help="필터 없이도 대상이 명확한 직접 비교 문항 ID (반복 가능)")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    if args.k < 1:
        parser.error("k는 1 이상이어야 합니다.")
    if args.eval and args.k > 50:
        parser.error("평가 K는 문서 후보 수 50을 넘을 수 없습니다.")
    docs = load_documents(args.data)
    chunks = split_documents(docs, args.size, args.overlap)
    print(f"본문이 있는 페이지 {len(docs)}개 → 청크 {len(chunks)}개")
    if args.preview:
        for chunk in chunks[:3]:
            print(chunk.metadata, chunk.page_content)
        return

    if args.eval:
        from evaluation.baseline import prepare_sample, search_chroma
        from evaluation.dataset import load_legacy, load_v1
        from evaluation.evaluate import evaluate

        dataset = load_v1() if args.eval == "v1" else load_legacy(Path(args.eval))
        lookup = prepare_sample(chunks)
        if args.eval == "v1":
            required = {doc for case in dataset.baseline for doc in case.label.relevant_doc_ids}
            missing = required - {chunk.metadata["doc_id"] for chunk in chunks}
            if missing:
                parser.error(f"색인 대상에 V1 정답 문서가 없습니다. {sorted(missing)}")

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
        output = args.eval_output or Path("evaluation/results") / datetime.now().strftime(
            "%Y%m%d-%H%M%S-%f")
        summaries = evaluate(dataset.baseline, lookup, partial(search_chroma, store),
                             args.k, output, comparable_qids=args.comparable_qid)
        for row in summaries:
            if row["category"] == "all":
                print(row["scenario"], f"Hit@{args.k}", row["evidence_hit_rate"],
                      f"MRR@{args.k}", row["evidence_mrr"], "검색 오류", row["service_error_count"])
        print("평가 결과", output)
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
