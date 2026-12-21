"""Phase 5 검색 실험. 같은 색인에 서비스 K별로 요청하고 실행 설정과 분석표를 보존한다."""

import argparse
import hashlib
import json
import platform
import shlex
import subprocess
import sys
from datetime import datetime, timezone
from functools import partial
from importlib.metadata import version
from pathlib import Path

from langchain_core.documents import Document

from evaluation.question_sets import QUESTION_SETS, question_set_path
from src.chunking.recursive import split_documents
from src.embeddings.rfp_demo import DemoEmbeddings
from src.pipelines.rfp_settings import CHUNK_OVERLAP, CHUNK_SIZE, EMBED_MODEL
from src.retrieval.rfp_search import format_context
from src.utils.rfp_documents import load_documents

from .analysis import DOCUMENT_K, analyze
from .baseline import prepare_sample, search_chroma
from .chunk_lookup import ChunkLookup
from .dataset import load_legacy, load_v0, load_v1
from .evaluate import DOCUMENT_CANDIDATES, evaluate

ROOT = Path(__file__).resolve().parents[1]
SERVICE_K = (1, 3, 4, 5, 10, 20)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_structure(path, expected_hash):
    """원본 ID와 머리말을 유지한다. 인덱스에는 검색과 출처에 필요한 메타데이터만 넣는다."""
    lookup = ChunkLookup.from_jsonl(path, expected_hash)
    chunks = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            if row["method"] != "structure_v2":
                raise ValueError("structure_v2 청크가 필요합니다.")
            chunks.append(Document(page_content=row["text"], metadata={
                "chunk_id": row["chunk_id"], "doc_id": row["doc_id"],
                "page": row["page_start"], "page_end": row["page_end"],
                "agency": row["org"], "title": row["biz"],
            }))
    return chunks, lookup


def git_version():
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                            text=True, check=False)
    return result.stdout.strip() or None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--structure", type=Path, help="구조 청크 JSONL. 생략하면 샘플 사용")
    parser.add_argument("--question-set", choices=QUESTION_SETS, default="V1")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--openai", action="store_true", help="실제 유료 임베딩 사용")
    parser.add_argument("--tokens", action="store_true", help="cl100k_base로 전달 컨텍스트 측정")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    now = datetime.now(timezone.utc)
    output = args.output or ROOT / "evaluation/results" / now.strftime("run-%Y%m%d-%H%M%S-%f")
    if output.exists():
        parser.error("기존 결과를 덮어쓸 수 없습니다. 새 폴더를 지정하세요.")
    if args.question_set == "V0" and not args.structure:
        parser.error("V0 평가에는 --structure가 필요합니다.")
    if args.structure:
        questions_path = question_set_path(args.data_dir, args.question_set)
        paths = [args.structure, questions_path]
        if args.question_set == "V0":
            cases = load_v0(questions_path.parent).cases
        else:
            paths.extend((questions_path.parent / "v1_retrieval_labels.json",
                          questions_path.parent / "v1_questions_50.sha256"))
            cases = load_v1(questions_path.parent).baseline
        hashes = {p.name: digest(p) for p in paths}
        chunks, lookup = load_structure(args.structure, hashes[args.structure.name])
    else:
        paths = [args.data_dir / "processed/rfp_sample.jsonl", ROOT / "evaluation/rfp_cases.jsonl"]
        hashes = {p.name: digest(p) for p in paths}
        cases = load_legacy(paths[1]).baseline
        chunks = split_documents(load_documents(paths[0]))
        lookup = prepare_sample(chunks)
    by_id = {c.metadata["chunk_id"]: c for c in chunks}
    docs = {c.metadata["doc_id"] for c in chunks}
    missing = {lookup.canonical(d) for c in cases for d in c.label.relevant_doc_ids} - docs
    if missing:
        parser.error(f"색인에 정답 문서 누락 {sorted(missing)}")
    encoder = None
    if args.tokens or args.openai:
        import tiktoken
        encoder = tiktoken.get_encoding("cl100k_base")

    from src.vectorstore.memory import build_store
    store = build_store(chunks, None if args.openai else DemoEmbeddings())
    search = partial(search_chroma, store)
    output.mkdir(parents=True)
    sources = [*sorted((ROOT / "evaluation").glob("*.py")),
               *sorted((ROOT / "evaluation/metrics").glob("*.py")),
               *[ROOT / "src" / f for f in ("chunking/recursive.py", "vectorstore/memory.py",
                  "embeddings/rfp_demo.py", "embeddings/rfp_openai.py", "pipelines/rfp_settings.py",
                  "retrieval/rfp_search.py", "retrieval/contract.py", "utils/rfp_documents.py")]]
    config = dict(
        run_id=output.name, started_utc=now.isoformat(), git_commit=git_version(),
        source_sha256={str(p.relative_to(ROOT)): digest(p) for p in sources},
        command=shlex.join(["python", "-m", "evaluation.experiment", *sys.argv[1:]]),
        python=platform.python_version(), platform=platform.platform(),
        packages={p: version(p) for p in ("chromadb", "langchain-chroma", "numpy")},
        inputs_sha256=hashes, questions=len(cases), documents=len(docs), chunks=len(chunks),
        question_set=args.question_set if args.structure else "sample",
        collection=store._collection.name, distance="cosine", matching="body_text",
        model=EMBED_MODEL if args.openai else "DemoEmbeddings", semantic=args.openai,
        dimensions=len(store.get(limit=1, include=["embeddings"])["embeddings"][0]),
        input_policy="structure_v2_with_header" if args.structure else "recursive_page",
        recursive_settings=None if args.structure else dict(size=CHUNK_SIZE, overlap=CHUNK_OVERLAP),
        service_k=SERVICE_K, document_k=DOCUMENT_K, document_candidates=DOCUMENT_CANDIDATES,
        concurrency=1, repeats=1, warmup=0, cache="same collection, no explicit reset",
        tokenizer=encoder.name if encoder else None,
    )
    (output / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False),
                                        encoding="utf-8")
    rows = []
    for k in SERVICE_K:
        directory = output / f"k{k}"
        evaluate(cases, lookup, search, k, directory)
        for line in (directory / "per_question.jsonl").read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            hits = [by_id[h["chunk_id"]] for h in row["service_hits"]]
            row["service_doc_ids"] = [c.metadata["doc_id"] for c in hits]
            row["context_tokens"] = None
            if not row["service_error"] and encoder:
                row["context_tokens"] = len(encoder.encode_ordinary(format_context(hits)))
            rows.append(row)
    with (output / "records.jsonl").open("x", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    analyze(rows, output)
    print(f"{output} · {len(rows)}건 · {config['model']}")


if __name__ == "__main__":
    main()
