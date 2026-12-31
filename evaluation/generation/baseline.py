"""Naive RAG 생성 베이스라인. 검색한 청크로 답변을 만들어 생성 평가 입력(answers.jsonl, run_info.json)을 남긴다.

실험 이름은 RFP_CONFIG_FILE로 고른 실험설정 파일 이름이다(docs/experiment-naming.md).
전체 문항 실행은 {RFP_DATA_DIR}/runs/{실험 이름}/generation/에, --limit 실행은 흐름 확인용이라 runs/_demo/에 쓴다.
--demo는 모델을 부르지 않는 스모크다. demo 색인으로 검색하고 정해진 답변을 쓰며, 결과는 항상 runs/_demo/에 쓴다.
"""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

import openai
from dotenv import dotenv_values
from langchain_core.messages import AIMessage

from evaluation import runs
from evaluation.corpus import ScopedRetriever, search_doc_ids
from evaluation.generation.files import recorded_question_path
from evaluation.generation.judge import check_tracing_off
from evaluation.generation.techniques.compose import build_messages, build_system_prompt, prompt_record
from evaluation.generation.techniques.history import rewrite_question
from evaluation.generation.techniques.usage import TokenMeter
from src.chunking.embedding_input import read_structure
from src.config import PROJECT_ROOT, ConfigurationError, GenerationConfig, load_settings, require_chunk_file
from src.llm.client import create_llm
from src.retrieval.context import format_context
from src.retrieval.contract import RetrievedChunk
from src.retrieval.factory import retriever_builder
from src.vectorstore import chroma
from src.vectorstore.documents import structure_documents
from src.vectorstore.index import prepare_index


PROMPT_VERSION = "baseline-v1"

SYSTEM_PROMPT = """당신은 제안요청서(RFP) 분석 전문가입니다.
다음 원칙에 따라 사용자의 질문에 답변하세요.

1. 제공된 문서 내용에 근거하여 답변하세요.
2. 문서에서 확인할 수 없는 정보는 추측하지 마세요.
3. 질문의 전제가 문서 내용과 다르면 바로잡아 주세요.
4. 일부 정보만 확인할 수 있다면 확인 가능한 내용만 답변하세요.
5. 여러 문서를 비교할 때는 각 문서의 정보를 구분하세요.
6. 답변의 근거가 되는 문서 ID를 명시하세요.
7. 답변은 한국어로 명확하게 작성하세요.
"""


class DemoLLM:
    """--demo에서 생성 모델 대신 쓴다. 외부로 아무것도 보내지 않고 늘 같은 답변을 돌려준다."""

    def invoke(self, messages):
        return AIMessage("demo 답변입니다. 생성 모델을 부르지 않았습니다.")


def load_questions(path: Path) -> list[dict]:
    """평가 질문 세트 JSON 파일을 불러온다."""

    with path.open("r", encoding="utf-8") as file:
        questions = json.load(file)

    return questions


def get_question_set_version(questions: list[dict]) -> str:
    """질문셋의 버전 정보를 확인한다."""

    versions = {item.get("version") for item in questions}

    if len(versions) != 1 or not all(versions):
        raise ValueError("질문셋 버전이 누락되었거나 일치하지 않습니다.")

    return versions.pop()


def select_questions(
    questions: list[dict],
    limit: int | None = None,
) -> list[dict]:
    """평가 문항을 유형별로 순환 선택한다."""

    if limit is None:
        return questions

    if limit < 1:
        raise ValueError("문항 수는 1 이상이어야 합니다.")

    groups = {}

    for item in questions:
        category = item["category"]
        groups.setdefault(category, []).append(item)

    selected = []

    while len(selected) < min(limit, len(questions)):
        for group in groups.values():
            if group:
                selected.append(group.pop(0))

            if len(selected) == limit:
                break

    return selected


def retrieve_chunks(retriever, question: str, top_k: int):
    return asyncio.run(
        retriever.retrieve(question, top_k=top_k)
    )


def build_contexts(
    results: list[RetrievedChunk],
    documents: dict,
) -> list[dict]:
    """검색 결과에 출처 정보를 추가하고 채점용 근거를 구성한다."""

    contexts = []

    for chunk in results:
        context = {
            "chunk_id": chunk.chunk_id,
            "doc_id": chunk.doc_id,
            "text": format_context([chunk], documents),
        }
        contexts.append(context)

    return contexts


def generate_answer(
    llm,
    question: str,
    contexts: list[dict],
    system_prompt: str = SYSTEM_PROMPT,
    *,
    history=(),
    options: GenerationConfig = GenerationConfig(),
):
    """검색 결과를 기반으로 답변을 생성한다. history와 options를 주지 않으면 기법 없이 답한다."""

    return llm.invoke(
        build_messages(system_prompt, question, contexts, history, options)
    )


def evaluate_question(
    llm,
    retriever,
    item: dict,
    model: str,
    top_k: int,
    documents: dict,
    options: GenerationConfig = GenerationConfig(),
) -> dict:
    """문항 하나의 검색, 답변 생성 및 실행 정보를 기록한다. options에서 켠 기법을 차례로 적용한다."""

    start = perf_counter()

    contexts = []
    answer = None
    input_tokens = None
    output_tokens = None
    error = None

    technique = {}   # 기법이 남기는 기록. 남길 것이 없으면 결과에 넣지 않는다
    meter = TokenMeter(llm)   # 기법이 LLM을 더 불러도 토큰 수가 모두 더해진다

    try:
        question = item["question"]
        history = (item.get("history") or []) if options.history else []
        query = question

        if history:
            rewritten = rewrite_question(meter, question, history)
            if rewritten:
                query = technique["search_query"] = rewritten
            else:
                # 빈 글로는 검색할 수 없으므로 원래 질문을 쓰고, 기법을 적용하지 못했다고 남긴다
                technique["fallback"] = ["history"]

        results = retrieve_chunks(retriever, query, top_k)
        contexts = build_contexts(results, documents)

        response = generate_answer(
            meter,
            question,
            contexts,
            build_system_prompt(SYSTEM_PROMPT, options),
            history=history,
            options=options,
        )

        answer = response.text
        input_tokens = meter.input_tokens
        output_tokens = meter.output_tokens

    except (
        openai.AuthenticationError,
        openai.PermissionDeniedError,
        openai.RateLimitError,
    ) as exc:
        raise RuntimeError(
            f"평가 실행 중단: {type(exc).__name__}"
        ) from None

    except Exception as exc:
        answer = None
        error = type(exc).__name__

    latency_sec = perf_counter() - start

    row = {
        "qid": item["qid"],
        "answer": answer,
        "contexts": contexts,
        "model": model,
        "latency_sec": round(latency_sec, 3),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "error": error,
    }

    if technique:
        row["technique"] = technique

    return row


def plan_run_dir(settings, limit: int | None, now: datetime | None = None, demo: bool = False) -> tuple[str, Path]:
    """(실행 ID, 결과 폴더)를 정한다. 폴더는 아직 만들지 않는다.

    실험 이름은 실험설정 파일 이름이다. 전체 문항 실행은 runs/{실험 이름}/generation/에 쓰고 실행 ID는 실험 이름이다.
    --limit과 --demo 실행은 흐름 확인용이라 실험 폴더를 차지하지 않도록 runs/_demo/{실험 이름}-{시각}/에 쓴다.
    이름이 규칙에 맞지 않으면 ValueError, 이미 결과가 있으면 FileExistsError.
    """

    name = settings.config_file.stem

    if demo or limit is not None:
        run_dir = runs.demo_dir(settings.data_dir, name, now)
        return run_dir.name, run_dir

    run_dir = runs.experiment_dir(settings.data_dir, name) / "generation"

    if run_dir.exists():
        raise FileExistsError(
            f"이미 생성 결과가 있습니다: {run_dir}. "
            "설정을 바꿨다면 새 번호로 실험설정 파일을 만드세요(docs/experiment-naming.md)."
        )

    return name, run_dir


def create_run_dir(settings, run_dir: Path) -> None:
    """결과 폴더를 만들고 실험설정 파일 사본(setting.toml)을 남긴다.

    실험 폴더에서는 검색 평가와 같은 사본을 runs/{실험 이름}/setting.toml에 두고,
    결과가 나온 뒤 설정 파일을 고쳤으면 ValueError로 멈춘다.
    """

    if run_dir.name == "generation":
        # 사본이 지금 설정과 다르면 폴더를 만들기 전에 멈춘다
        runs.keep_setting(settings.config_file, run_dir.parent)
        run_dir.mkdir(exist_ok=False)
    else:
        run_dir.mkdir(parents=True, exist_ok=False)
        runs.keep_setting(settings.config_file, run_dir)


def get_file_sha256(path: Path) -> str:
    """파일 내용의 SHA-256 해시를 반환한다."""

    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def get_code_version() -> dict:
    """현재 Git 커밋과 미커밋 변경 여부를 확인한다."""

    commit_sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"],
        text=True,
    ).strip()

    status = subprocess.check_output(
        ["git", "status", "--porcelain"],
        text=True,
    ).strip()

    return {
        "commit_sha": commit_sha,
        "dirty": bool(status),
    }


def save_run_info(
    run_dir: Path,
    run_id: str,
    settings,
    changed: str,
    question_set: str,
    question_set_path: Path,
    chunk_data_path: Path,
    questions: list[dict],
    limit: int | None,
    spec: chroma.IndexSpec,
):
    """실험 설정 및 재현에 필요한 정보를 저장한다."""

    prompt = prompt_record(SYSTEM_PROMPT, settings.generation)   # 켠 기법의 지시문까지 넣은 글

    run_info = {
        "run_id": run_id,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "question_set": question_set,
        "context_mode": "retrieved",
        "changed": changed,
        "generation": settings.llm.model_dump(),
        "techniques": settings.generation.model_dump(),
        "retrieval": {**settings.retrieval.model_dump(), "parent_child": runs.parent_child_record(settings),
                      "reranking": runs.reranking_record(settings), "hybrid": runs.hybrid_record(settings)},
        "search_doc_ids": search_doc_ids(question_set),
        "question_data": {
            # 채점기가 이 위치의 질문셋을 읽는다
            "path": recorded_question_path(settings.data_dir, question_set_path),
            "file": question_set_path.name,
            "sha256": get_file_sha256(question_set_path),
            "limit": limit,
            "count": len(questions),
            "qids": [item["qid"] for item in questions],
        },
        "chunk_data": {
            "file": chunk_data_path.name,
            "sha256": spec.source_sha256,
            "count": spec.chunk_count,
        },
        "embedding": {
            "provider": spec.provider,
            "model": spec.model,
        },
        "vectorstore": {
            "collection_name": spec.name,
        },
        "prompt": {
            "version": PROMPT_VERSION,
            "sha256": hashlib.sha256(
                prompt.encode("utf-8")
            ).hexdigest(),
        },
        "code": get_code_version(),
    }

    with (run_dir / "run_info.json").open("w", encoding="utf-8") as file:
        json.dump(run_info, file, ensure_ascii=False, indent=2)

    (run_dir / "prompt.txt").write_text(
        prompt,
        encoding="utf-8",
    )


def run_evaluation(
    llm,
    retriever,
    questions: list[dict],
    settings,
    run_dir: Path,
    documents: dict,
):
    """평가 질문별 답변을 생성하고 결과를 JSONL에 저장한다."""

    not_applied = []   # 켰지만 적용하지 못한 기법. 예: "V0-C-01(history)"

    with (run_dir / "answers.jsonl").open("w", encoding="utf-8") as file:
        for index, item in enumerate(questions, start=1):

            result = evaluate_question(
                llm,
                retriever,
                item,
                settings.llm.model,
                settings.retrieval.top_k,
                documents,
                settings.generation,
            )

            file.write(json.dumps(result, ensure_ascii=False) + "\n")
            file.flush()

            print(
                f"[{index}/{len(questions)}]",
                result["qid"],
                f"응답시간: {result['latency_sec']}초",
                f"입력 토큰: {result['input_tokens']}",
                f"출력 토큰: {result['output_tokens']}",
                f"오류: {result['error']}",
            )

            fallback = result.get("technique", {}).get("fallback")
            if fallback:
                not_applied.append(f"{result['qid']}({', '.join(fallback)})")

    print("평가 결과 저장 완료:", run_dir)

    if not_applied:
        print("기법을 적용하지 못한 문항:", ", ".join(not_applied))


def main(argv: list[str] | None = None):
    parser = argparse.ArgumentParser(
        description="Naive RAG 생성 베이스라인 평가"
    )
    parser.add_argument("--changed", required=True, help="이 실험에서 바꾼 것. 비교표에 나온다")
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=None,
                        help="유형별로 돌아가며 고른 문항 수. 주면 흐름 확인용으로 runs/_demo/에 쓴다")
    parser.add_argument("--demo", action="store_true",
                        help="스모크. 임베딩과 생성 모델을 부르지 않고 demo 색인과 정해진 답변으로 흐름만 확인한다")

    args = parser.parse_args(argv)

    check_tracing_off(
        os.environ,
        dotenv_values(
            PROJECT_ROOT / ".env",
            interpolate=False,
        ),
    )

    settings = load_settings()

    if args.demo:
        # 기록에 실제 모델 이름이 남아 진짜 결과로 보이지 않게 한다
        settings = replace(settings, llm=settings.llm.model_copy(update={"provider": "demo", "model": "demo"}))

    question_set_path = args.questions

    try:
        chunk_data_path = require_chunk_file(settings)
    except ConfigurationError as exc:
        parser.error(str(exc))

    questions = load_questions(question_set_path)
    question_set = get_question_set_version(questions)
    questions = select_questions(questions, args.limit)

    try:
        run_id, run_dir = plan_run_dir(settings, args.limit, datetime.now(timezone.utc), args.demo)
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))

    rows, source_hash = read_structure(chunk_data_path)
    chunks = structure_documents(rows, settings.chunking.method)

    documents = {
        chunk.metadata["doc_id"]: {
            "agency": chunk.metadata["agency"],
            "title": chunk.metadata["title"],
        }
        for chunk in chunks
    }

    try:
        build_retriever = retriever_builder(settings, rows)
    except ConfigurationError as exc:
        parser.error(str(exc))

    llm = DemoLLM() if args.demo else create_llm(
        settings.llm,
        openai_api_key=settings.openai_api_key,
        local_base_url=settings.local_llm_base_url,
    )

    with prepare_index(
        settings,
        use_configured=not args.demo,
        source_hash=source_hash,
        count=len(chunks),
    ) as (client, spec, embeddings):

        store = chroma.open_store(client, spec, embeddings)
        retriever = ScopedRetriever(build_retriever(store), question_set)

        # 색인을 연 뒤에 폴더를 만든다. 색인이 없어 멈춘 실행이 빈 폴더로 실험 이름을 차지하지 않게 한다.
        try:
            create_run_dir(settings, run_dir)
        except ValueError as exc:
            parser.error(str(exc))

        save_run_info(
            run_dir=run_dir,
            run_id=run_id,
            settings=settings,
            changed=args.changed,
            question_set=question_set,
            question_set_path=question_set_path,
            chunk_data_path=chunk_data_path,
            questions=questions,
            limit=args.limit,
            spec=spec,
        )

        run_evaluation(
            llm=llm,
            retriever=retriever,
            questions=questions,
            settings=settings,
            run_dir=run_dir,
            documents=documents,
        )


if __name__ == "__main__":
    main()
