import argparse
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from shutil import copyfile
from time import perf_counter

import openai
from langchain_core.documents import Document

from src.config import load_settings
from src.llm.client import create_llm
from src.utils.rfp_documents import read_data
from src.vectorstore.memory import build_store
from src.retrieval.rfp_search import get_retriever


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


def load_chunks(path: Path) -> list[Document]:
    """청킹 완료 데이터를 LangChain Document 객체로 변환한다."""

    rows = read_data(path)
    chunks = []

    for row in rows:
        chunk = Document(
            page_content=row["text"],
            metadata={
                "chunk_id": row["chunk_id"],
                "doc_id": row["doc_id"],
                "agency": row["org"],
                "title": row["biz"],
                "page": row["page_start"],
                "page_start": row["page_start"],
                "page_end": row["page_end"],
                "chunk_type": row["chunk_type"],
            },
        )

        chunks.append(chunk)

    return chunks


def create_retriever(
    data_path: Path,
    top_k: int,
    limit: int | None = None,
):
    """청킹 완료 데이터를 기반으로 검색 객체를 생성한다."""

    chunks = load_chunks(data_path)

    if limit is not None:
        if limit < 1:
            raise ValueError("limit은 1 이상이어야 합니다.")

        chunks = chunks[:limit]

    store = build_store(chunks)
    retriever = get_retriever(store, k=top_k)

    return retriever


def retrieve_chunks(retriever, question: str):
    """평가 질문을 기반으로 관련 청크를 검색한다."""

    return retriever.invoke(question)


def build_contexts(results: list[Document]) -> list[dict]:
    """검색 결과를 팀 공통 contexts 저장 규격으로 변환한다."""

    contexts = []

    for doc in results:
        context = {
            "chunk_id": doc.metadata["chunk_id"],
            "doc_id": doc.metadata["doc_id"],
            "text": doc.page_content,
        }

        contexts.append(context)

    return contexts


def generate_answer(llm, question: str, contexts: list[dict]):
    """검색 결과를 기반으로 답변을 생성한다."""

    context_text = "\n\n".join(
        f"[문서 ID: {context['doc_id']} | 청크 ID: {context['chunk_id']}]\n"
        f"{context['text']}"
        for context in contexts
    )

    messages = [
        ("system", SYSTEM_PROMPT),
        (
            "human",
            f"참고 문서:\n{context_text}\n\n질문:\n{question}",
        ),
    ]

    return llm.invoke(messages)


def evaluate_question(
    llm,
    retriever,
    item: dict,
    model: str,
) -> dict:
    """문항 하나의 검색, 답변 생성 및 실행 정보를 기록한다."""

    start = perf_counter()

    contexts = []
    answer = None
    input_tokens = None
    output_tokens = None
    error = None

    try:
        results = retrieve_chunks(retriever, item["question"])
        contexts = build_contexts(results)

        response = generate_answer(llm, item["question"], contexts)

        answer = response.text
        usage = response.usage_metadata or {}

        input_tokens = usage.get("input_tokens")
        output_tokens = usage.get("output_tokens")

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

    return {
        "qid": item["qid"],
        "answer": answer,
        "contexts": contexts,
        "model": model,
        "latency_sec": round(latency_sec, 3),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "error": error,
    }


def create_run_dir(data_dir: Path, run_id: str) -> Path:
    """실험 이름을 검증하고 결과 저장 폴더를 생성한다."""

    if not re.fullmatch(r"[a-zA-Z0-9_-]+", run_id):
        raise ValueError(
            "실험 이름은 영문, 숫자, 하이픈, 밑줄만 사용할 수 있습니다."
        )

    run_dir = data_dir / "evaluation" / "runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=False)

    return run_dir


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
    settings,
    changed: str,
    question_set: str,
    question_set_path: Path,
    chunk_data_path: Path,
    questions: list[dict],
    limit: int | None,
    chunk_limit: int | None,
):
    """실험 설정 및 재현에 필요한 정보를 저장한다."""

    run_info = {
        "run_id": run_dir.name,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "question_set": question_set,
        "context_mode": "retrieved",
        "changed": changed,
        "generation": settings.llm.model_dump(),
        "retrieval": settings.retrieval.model_dump(),
        "question_data": {
            "file": question_set_path.name,
            "sha256": get_file_sha256(question_set_path),
            "limit": limit,
            "count": len(questions),
            "qids": [item["qid"] for item in questions],
        },
        "chunk_data": {
            "file": chunk_data_path.name,
            "sha256": get_file_sha256(chunk_data_path),
            "limit": chunk_limit,
        },
        "prompt": {
            "version": PROMPT_VERSION,
            "sha256": hashlib.sha256(
                SYSTEM_PROMPT.encode("utf-8")
            ).hexdigest(),
        },
        "code": get_code_version(),
    }

    with (run_dir / "run_info.json").open("w", encoding="utf-8") as file:
        json.dump(run_info, file, ensure_ascii=False, indent=2)

    copyfile(settings.config_file, run_dir / "experiment.toml")

    (run_dir / "prompt.txt").write_text(
        SYSTEM_PROMPT,
        encoding="utf-8",
    )


def run_evaluation(
    llm,
    retriever,
    questions: list[dict],
    settings,
    run_dir: Path,
):
    """평가 질문별 답변을 생성하고 결과를 JSONL에 저장한다."""

    save_run_info(run_dir, settings, changed)

    with (run_dir / "answers.jsonl").open("w", encoding="utf-8") as file:
        for index, item in enumerate(questions, start=1):

            result = evaluate_question(
                llm,
                retriever,
                item,
                settings.llm.model,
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

    print("평가 결과 저장 완료:", run_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Naive RAG 생성 베이스라인 평가"
    )
    parser.add_argument("--run", required=True)
    parser.add_argument("--changed", required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--chunk-limit", type=int, default=None)

    args = parser.parse_args()

    settings = load_settings()

    question_set_path = args.questions

    chunk_data_path = (
        settings.data_dir / "processed"
        / "structure_chunks_최종_14563_64600eca.jsonl"
    )

    questions = load_questions(question_set_path)
    question_set = get_question_set_version(questions)
    questions = select_questions(questions, args.limit)

    run_dir = create_run_dir(settings.data_dir, args.run)

    save_run_info(
        run_dir=run_dir,
        settings=settings,
        changed=args.changed,
        question_set=question_set,
        question_set_path=question_set_path,
        chunk_data_path=chunk_data_path,
        questions=questions,
        limit=args.limit,
        chunk_limit=args.chunk_limit,
    )

    llm = create_llm(
        settings.llm,
        openai_api_key=settings.openai_api_key,
        local_base_url=settings.local_llm_base_url,
    )

    llm = create_llm(
        settings.llm,
        openai_api_key=settings.openai_api_key,
        local_base_url=settings.local_llm_base_url,
    )

    retriever = create_retriever(
        chunk_data_path,
        top_k=settings.retrieval.top_k,
        limit=args.chunk_limit,
    )

    run_evaluation(
        llm=llm,
        retriever=retriever,
        questions=questions,
        settings=settings,
        run_dir=run_dir,
        changed=args.changed,
    )
