"""Phase 5 검색 실험. 같은 색인에 서비스 K별로 요청하고 실행 설정과 분석표를 보존한다."""

import argparse
import asyncio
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

from src.config import ConfigurationError, load_settings
from src.chunking.embedding_input import read_structure
from src.retrieval.context import format_context
from src.retrieval.contract import RetrievedChunk
from src.retrieval.factory import retriever_builder
from src.vectorstore import chroma
from src.vectorstore.documents import structure_body, structure_documents
from src.vectorstore.index import add_embedding_options, prepare_index, uses_configured_embeddings

from evaluation import runs
from evaluation.corpus import ScopedRetriever, search_doc_ids

from .analysis import DOCUMENT_K, analyze
from .baseline import search_chroma
from .chunk_lookup import ChunkLookup
from .dataset import load_v0, load_v1
from .evaluate import DOCUMENT_CANDIDATES, evaluate

ROOT = Path(__file__).resolve().parents[2]
# 질문셋 → (data 폴더 안의 위치, 필요한 파일, 읽는 함수)
QUESTION_SETS = {
    "V0": ("evaluation/v0", ("v0_questions_50.json", "v0_retrieval_labels.json",
                             "v0_questions_50.sha256"), load_v0),
    "V1": ("evaluation/v1", ("v1_questions_50.json", "v1_retrieval_labels.json",
                             "v1_questions_50.sha256"), load_v1),
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_structure(path, expected_hash, method):
    """청크 파일의 행, 색인에 넣는 Document, 정답 대조용 조회표를 돌려준다.

    원본 ID와 머리말을 유지한다. 인덱스에는 검색과 출처에 필요한 메타데이터만 넣는다.
    method는 설정의 [chunking] method다. 그 설정이 가리키지 않는 parent 청크 파일은 None을 넣어 대조하지 않는다.
    """
    rows, source_hash = read_structure(path)
    if source_hash != expected_hash:
        raise ValueError("청크 파일과 컬렉션의 SHA-256 불일치")
    return rows, structure_documents(rows, method), ChunkLookup(rows)


def git_version():
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                            text=True, check=False)
    return result.stdout.strip() or None


def result_dir(args, settings, now, use_configured):
    """결과를 쓸 폴더. 실험 이름은 실험설정 파일 이름이다.

    --output을 주면 그곳에 쓴다. demo 임베딩은 점수에 의미가 없으므로 runs/_demo/에 쓰고,
    실제 임베딩(--openai, --configs-provider) 실행만 runs/{실험 이름}/retrieval/에 쓰며 설정 파일 사본을 남긴다.
    """
    if args.output:
        return args.output
    name = settings.config_file.stem
    if not use_configured:
        return runs.demo_dir(settings.data_dir, name, now)
    folder = runs.experiment_dir(settings.data_dir, name)
    if not (folder / "retrieval").exists():
        runs.keep_setting(settings.config_file, folder)
    return folder / "retrieval"


def main():
    asyncio.run(_run())


async def _run():
    parser = argparse.ArgumentParser(description=__doc__)
    add_embedding_options(parser)
    parser.add_argument("--question-set", choices=QUESTION_SETS, default="V0",
                        help="평가 질문셋 (기본 V0)")
    parser.add_argument("--tokens", action="store_true", help="cl100k_base로 전달 컨텍스트 측정")
    parser.add_argument("--comparable-qid", action="append", default=[],
                        help="필터 없이도 대상이 명확한 직접 비교 문항 ID (반복 가능)")
    parser.add_argument("--output", type=Path, help="결과 폴더. 생략하면 {RFP_DATA_DIR}/runs/{실험 이름}/retrieval/ (demo는 runs/_demo/)")
    parser.add_argument("--k", type=int, nargs="+", choices=range(1, 21), metavar="K",
                        help="평가할 청크 수(1~20). 생략하면 팀 공통 top_k만 사용")
    args = parser.parse_args()
    try:
        settings = load_settings()
        use_configured = uses_configured_embeddings(args, settings)
    except ConfigurationError as exc:
        parser.error(str(exc))
    # 청크 파일은 설정 파일의 [chunking] path만 정한다. 실험 폴더의 setting.toml과 실제로 쓴 파일이 달라지지 않는다.
    structure_path = settings.chunk_file
    folder, files, load_cases = QUESTION_SETS[args.question_set]
    questions_dir = settings.data_dir / folder
    service_k = settings.retrieval.top_k
    evaluation_ks = list(dict.fromkeys(args.k or [service_k]))
    parent_child = settings.parent_child
    if parent_child is not None and max(evaluation_ks) > parent_child.candidate_k:
        parser.error(f"평가 K는 [parent_child] candidate_k({parent_child.candidate_k}) 이하여야 합니다. "
                     "child를 그만큼만 찾으므로 parent가 더 나올 수 없습니다.")
    print(f"질문셋 {args.question_set}, 서비스 K={service_k}, 평가 K={evaluation_ks}", flush=True)
    now = datetime.now(timezone.utc)
    experiment = settings.config_file.stem
    try:
        output = result_dir(args, settings, now, use_configured)
    except ValueError as exc:
        parser.error(str(exc))
    if output.exists():
        parser.error(f"기존 결과를 덮어쓸 수 없습니다: {output}. "
                     "설정을 바꿨다면 새 번호로 실험설정 파일을 만드세요(docs/experiment-naming.md).")
    # 실험 폴더에 쓸 때는 폴더 이름(retrieval)이 아니라 실험 이름이 실행 ID다
    run_id = experiment if output == runs.runs_root(settings.data_dir) / experiment / "retrieval" else output.name
    print(f"실험 {experiment} → {output}", flush=True)
    paths = [structure_path, *(questions_dir / name for name in files)]
    missing_files = [str(path) for path in paths if not path.is_file()]
    if missing_files:
        parser.error("평가 입력 파일 누락: " + ", ".join(missing_files))
    hashes = {p.name: digest(p) for p in paths}
    cases = load_cases(questions_dir).baseline
    if not cases:
        parser.error(f"평가 가능한 {args.question_set} 문항이 없습니다.")
    if set(args.comparable_qid) - {c.qid for c in cases if c.search.filters}:
        parser.error("직접 비교 문항은 허용 필터가 있는 평가 문항이어야 합니다.")
    rows, chunks, lookup = load_structure(structure_path, hashes[structure_path.name], settings.chunking.method)
    # 검색 결과로 나오는 청크. parent-child 검색이면 색인한 child가 아니라 parent이고, 정답도 parent로 대조한다.
    results = chunks
    try:
        build_retriever = retriever_builder(settings, rows)
    except ConfigurationError as exc:
        parser.error(str(exc))
    parent_record = runs.parent_child_record(settings)
    if parent_record is not None:
        _, results, lookup = load_structure(settings.parent_chunk_file, parent_record["parent_sha256"], method=None)
    by_id = {c.metadata["chunk_id"]: c for c in results}
    docs = {c.metadata["doc_id"]: c.metadata for c in chunks}
    missing = {lookup.canonical(d) for c in cases for d in c.label.relevant_doc_ids} - docs.keys()
    if missing:
        parser.error(f"색인에 정답 문서 누락 {sorted(missing)}")
    scope = search_doc_ids(args.question_set)
    encoder = None
    if args.tokens:
        import tiktoken
        encoder = tiktoken.get_encoding("cl100k_base")

    try:
        connection = prepare_index(settings, use_configured, hashes[structure_path.name], len(chunks))
        with connection as (client, spec, embeddings):
            store = chroma.open_store(client, spec, embeddings)
            indexed_chunks = spec.chunk_count
            search = partial(
                search_chroma, ScopedRetriever(build_retriever(store), args.question_set), documents=docs,
                threshold=settings.retrieval.metadata_similarity_threshold,
            )
            output.mkdir(parents=True)
            sources = [*sorted((ROOT / "evaluation/retrieval").glob("*.py")),
                       *sorted((ROOT / "evaluation/retrieval/metrics").glob("*.py")),
                       *[ROOT / "src" / f for f in ("chunking/embedding_input.py", "config.py",
                          "vectorstore/chroma.py", "vectorstore/index.py", "pipelines/rag/build_index.py",
                          "embeddings/demo_embeddings.py", "embeddings/openai_embeddings.py",
                          "pipelines/rag/search.py", "retrieval/factory.py", "retrieval/chroma_retriever.py",
                          "retrieval/filters.py", "retrieval/context.py", "retrieval/contract.py",
                          "retrieval/parent_reranker.py", "retrieval/bge_reranker.py",
                          "retrieval/bm25.py", "retrieval/combine.py", "retrieval/hybrid.py",
                          "vectorstore/documents.py")]]
            config = dict(
                run_id=run_id, experiment=experiment,
                setting_sha256=digest(settings.config_file),
                started_utc=now.isoformat(), git_commit=git_version(),
                source_sha256={str(p.relative_to(ROOT)): digest(p) for p in sources},
                command=shlex.join(["python", "-m", "evaluation.retrieval.experiment", *sys.argv[1:]]),
                python=platform.python_version(), platform=platform.platform(),
                packages={p: version(p) for p in ("chromadb", "langchain-chroma", "numpy")},
                inputs_sha256=hashes, question_set=args.question_set, questions=len(cases),
                # 검색한 문서 수와 범위. 색인에는 전체 문서가 들어 있고, search_doc_ids가 None이면 전체에서 찾는다
                documents=len(docs) if scope is None else len(scope), search_doc_ids=scope, chunks=len(chunks),
                indexed_chunks=indexed_chunks,
                collection=spec.name, distance="cosine", matching="body_text",
                metadata_similarity_threshold=settings.retrieval.metadata_similarity_threshold,
                model=spec.model, embedding_provider=spec.provider, semantic=use_configured,
                dimensions=len(store.get(limit=1, include=["embeddings"])["embeddings"][0]),
                input_policy=f"{settings.chunking.method}_with_header",
                service_k=service_k, evaluation_ks=evaluation_ks,
                # None이면 문서 순위를 재지 않은 것이다
                document_k=DOCUMENT_K, document_candidates=DOCUMENT_CANDIDATES if parent_record is None else None,
                parent_child=parent_record,
                reranking=runs.reranking_record(settings),
                hybrid=runs.hybrid_record(settings),
                concurrency=1, repeats=1, warmup=0, cache="persistent Chroma HTTP collection",
                tokenizer=encoder.name if encoder else None,
            )
            (output / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False),
                                                encoding="utf-8")
            records = []
            for k in evaluation_ks:
                directory = output / f"k{k}"
                # parent-child 검색은 child candidate_k개에서 나온 parent만 돌려주므로 문서 후보 50개의 순위를 잴 수 없다.
                await evaluate(cases, lookup, search, k, directory, comparable_qids=args.comparable_qid,
                               rank_documents=parent_record is None)
                for line in (directory / "per_question.jsonl").read_text(encoding="utf-8").splitlines():
                    row = json.loads(line)
                    row["service_doc_ids"] = [h["doc_id"] for h in row["service_hits"]]
                    row["context_tokens"] = None
                    if not row["service_error"] and encoder:
                        hits = [
                            RetrievedChunk(**h, text=structure_body(by_id[h["chunk_id"]].page_content))
                            for h in row["service_hits"]
                        ]
                        row["context_tokens"] = len(encoder.encode_ordinary(format_context(hits, docs)))
                    records.append(row)
            with (output / "records.jsonl").open("x", encoding="utf-8") as stream:
                for row in records:
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            analyze(records, output)
            print(f"{output} · {len(records)}건 · {config['model']}")
    except (ConfigurationError, chroma.IndexUnavailable) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
