import hashlib
import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, create_autospec

import httpx
import openai
import pytest

from evaluation import generation_baseline as baseline
from evaluation.generation.judge import JudgeSetupError
from evaluation.generation_baseline import (
    create_run_dir,
    select_questions,
    get_question_set_version,
    evaluate_question,
    save_run_info,
)
from src.config import LLMConfig, RetrievalConfig
from src.retrieval.contract import RetrievedChunk
from src.vectorstore.chroma import IndexSpec


# 1. 실험 경로 검증

@pytest.mark.parametrize("run_id", ["../test", "/tmp/test", ""])
def test_invalid_run_id(tmp_path, run_id):
    with pytest.raises(ValueError):
        create_run_dir(tmp_path, run_id)


def test_duplicate_run_id(tmp_path):
    create_run_dir(tmp_path, "test-001")

    with pytest.raises(FileExistsError):
        create_run_dir(tmp_path, "test-001")


# 2. 질문 선택 및 버전 검증

def test_select_questions_by_category():
    questions = [
        {"qid": "A-01", "category": "A"},
        {"qid": "A-02", "category": "A"},
        {"qid": "B-01", "category": "B"},
        {"qid": "B-02", "category": "B"},
    ]

    selected = select_questions(questions, limit=2)

    assert [q["qid"] for q in selected] == ["A-01", "B-01"]


@pytest.mark.parametrize("version", ["V0", "V1", "V2"])
def test_question_set_version(version):
    questions = [{"version": version}]

    assert get_question_set_version(questions) == version


def test_mixed_question_set_versions():
    questions = [
        {"version": "V0"},
        {"version": "V1"},
    ]

    with pytest.raises(ValueError):
        get_question_set_version(questions)


# 3. 답변 생성 및 오류 처리 검증

def test_evaluate_question_success():
    retriever = Mock()
    retriever.retrieve = AsyncMock(
        return_value=[
            RetrievedChunk(
                chunk_id="CHUNK-01",
                doc_id="R001",
                text="테스트 근거 문서",
                page_start=1,
                page_end=1,
                score=0.9,
            )
        ]
    )

    llm = Mock()
    llm.invoke.return_value.text = "테스트 답변"
    llm.invoke.return_value.usage_metadata = {
        "input_tokens": 100,
        "output_tokens": 20,
    }

    result = evaluate_question(
        llm,
        retriever,
        {"qid": "TEST-01", "question": "테스트 질문"},
        "test-model",
        top_k=4,
        documents={
            "R001": {
                "agency": "테스트 기관",
                "title": "테스트 사업",
            }
        },
    )

    assert result["qid"] == "TEST-01"
    assert result["answer"] == "테스트 답변"
    assert result["input_tokens"] == 100
    assert result["output_tokens"] == 20
    assert result["error"] is None
    assert result["latency_sec"] >= 0
    assert result["contexts"] == [
        {
            "chunk_id": "CHUNK-01",
            "doc_id": "R001",
            "text": (
                "[R001 | 테스트 기관 | 테스트 사업 | p.1]\n"
                "테스트 근거 문서"
            ),
        }
    ]

    retriever.retrieve.assert_awaited_once_with(
        "테스트 질문", top_k=4
    )


def test_evaluate_question_error():
    retriever = Mock()
    retriever.retrieve = AsyncMock(
        side_effect=ValueError("검색 오류")
    )

    llm = Mock()

    result = evaluate_question(
        llm,
        retriever,
        {"qid": "TEST-01", "question": "테스트 질문"},
        "test-model",
        top_k=4,
        documents={},
    )

    assert result["answer"] is None
    assert result["error"] == "ValueError"

    llm.invoke.assert_not_called()


@pytest.mark.parametrize(
    ("error_class", "status_code"),
    [
        (openai.AuthenticationError, 401),
        (openai.PermissionDeniedError, 403),
        (openai.RateLimitError, 429),
    ],
)
def test_evaluate_question_fatal_api_error(error_class, status_code):
    retriever = Mock()
    retriever.retrieve = AsyncMock(return_value=[])

    llm = Mock()
    llm.invoke.side_effect = error_class(
        "테스트 오류",
        response=httpx.Response(
            status_code,
            request=httpx.Request("POST", "https://example.invalid"),
        ),
        body=None,
    )

    with pytest.raises(RuntimeError, match=error_class.__name__):
        evaluate_question(
            llm,
            retriever,
            {"qid": "TEST-01", "question": "테스트 질문"},
            "test-model",
            top_k=4,
            documents={},
        )

# 4. 실험 재현 정보 검증

def test_save_run_info(tmp_path, monkeypatch):
    question_path = tmp_path / "questions.json"
    question_path.write_text("[]", encoding="utf-8")

    chunk_path = tmp_path / "structure_chunks.jsonl"
    chunk_path.write_text("{}", encoding="utf-8")

    config_path = tmp_path / "experiment.toml"
    config_path.write_text(
        '[llm]\nmodel = "test-model"\n',
        encoding="utf-8",
    )

    settings = SimpleNamespace(
        config_file=config_path,
        llm=LLMConfig(
            provider="openai",
            model="test-model",
            timeout_seconds=120,
            max_retries=2,
        ),
        retrieval=RetrievalConfig(
            top_k=4,
            metadata_similarity_threshold=1.0,
        ),
    )

    spec = IndexSpec(
        prefix="rfp-test",
        model="test-embedding",
        source_sha256=hashlib.sha256(
            chunk_path.read_bytes()
        ).hexdigest(),
        chunk_count=1,
        provider="openai",
    )

    monkeypatch.setattr(
        "evaluation.generation_baseline.get_code_version",
        lambda: {"commit_sha": "test-commit", "dirty": False},
    )

    run_dir = create_run_dir(tmp_path, "test-001")

    save_run_info(
        run_dir=run_dir,
        settings=settings,
        changed="테스트 실험",
        question_set="V0",
        question_set_path=question_path,
        chunk_data_path=chunk_path,
        questions=[{"qid": "TEST-01"}],
        limit=1,
        spec=spec,
    )

    info = json.loads(
        (run_dir / "run_info.json").read_text(encoding="utf-8")
    )

    assert info["question_set"] == "V0"
    assert info["question_data"]["count"] == 1
    assert info["question_data"]["qids"] == ["TEST-01"]
    assert info["chunk_data"]["sha256"] == spec.source_sha256
    assert info["chunk_data"]["count"] == 1
    assert info["embedding"]["model"] == spec.model
    assert info["vectorstore"]["collection_name"] == spec.name
    assert info["code"]["commit_sha"] == "test-commit"

    assert (run_dir / "experiment.toml").is_file()
    assert (run_dir / "prompt.txt").is_file()

# 5. 전체 실행 흐름 검증

def test_main_end_to_end(tmp_path, monkeypatch):
    questions = [
        {
            "qid": f"TEST-{i:02d}",
            "version": "V0",
            "category": "F",
            "question": f"테스트 질문 {i}",
        }
        for i in range(1, 6)
    ]

    question_path = tmp_path / "questions.json"
    question_path.write_text(
        json.dumps(questions, ensure_ascii=False),
        encoding="utf-8",
    )

    processed_dir = tmp_path / "processed"
    processed_dir.mkdir()

    chunk_path = processed_dir / "structure_chunks.jsonl"

    row = {
        "chunk_id": "CHUNK-01",
        "doc_id": "R001",
        "method": "structure_v2",
        "org": "테스트 기관",
        "biz": "테스트 사업",
        "page_start": 1,
        "page_end": 1,
        "text": "[테스트 기관 | 테스트 사업]\n테스트 근거 문서",
    }

    chunk_path.write_text(
        json.dumps(row, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    config_path = tmp_path / "baseline.toml"
    config_path.write_text(
        '[llm]\nmodel = "test-model"\n',
        encoding="utf-8",
    )

    settings = SimpleNamespace(
        data_dir=tmp_path,
        config_file=config_path,
        openai_api_key="test-key",
        local_llm_base_url=None,
        llm=LLMConfig(
            provider="openai",
            model="test-model",
            timeout_seconds=120,
            max_retries=2,
        ),
        retrieval=RetrievalConfig(
            top_k=4,
            metadata_similarity_threshold=1.0,
        ),
    )

    spec = IndexSpec(
        prefix="rfp-test",
        model="test-embedding",
        source_sha256=hashlib.sha256(
            chunk_path.read_bytes()
        ).hexdigest(),
        chunk_count=1,
        provider="openai",
    )

    retriever = Mock()
    retriever.retrieve = AsyncMock(
        return_value=[
            RetrievedChunk(
                chunk_id="CHUNK-01",
                doc_id="R001",
                text="테스트 근거 문서",
                page_start=1,
                page_end=1,
                score=0.9,
            )
        ]
    )

    llm = Mock()
    llm.invoke.return_value.text = "테스트 답변"
    llm.invoke.return_value.usage_metadata = {
        "input_tokens": 100,
        "output_tokens": 20,
    }

    create_llm_mock = Mock(return_value=llm)

    monkeypatch.setattr(
        baseline, "load_settings", lambda: settings
    )
    monkeypatch.setattr(
        baseline, "create_llm", create_llm_mock
    )
    # autospec: 실제 prepare_index와 인자 이름이 다르면 TypeError로 실패한다.
    prepare_index_mock = create_autospec(
        baseline.prepare_index,
        return_value=nullcontext((Mock(), spec, Mock())),
    )
    monkeypatch.setattr(
        baseline, "prepare_index", prepare_index_mock
    )
    monkeypatch.setattr(
        baseline.chroma, "open_store", Mock()
    )
    monkeypatch.setattr(
        baseline, "ChromaRetriever", Mock(return_value=retriever)
    )
    monkeypatch.setattr(
        baseline,
        "get_code_version",
        lambda: {
            "commit_sha": "test-commit",
            "dirty": False,
        },
    )

    baseline.main([
        "--run", "test-e2e",
        "--changed", "전체 실행 흐름 검증",
        "--questions", str(question_path),
        "--limit", "5",
    ])

    run_dir = tmp_path / "evaluation" / "runs" / "test-e2e"

    answers = [
        json.loads(line)
        for line in (run_dir / "answers.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    ]

    info = json.loads(
        (run_dir / "run_info.json").read_text(encoding="utf-8")
    )

    assert len(answers) == 5
    assert [answer["qid"] for answer in answers] == [
        question["qid"] for question in questions
    ]
    assert all(answer["error"] is None for answer in answers)
    assert all(
        answer["answer"] == "테스트 답변"
        for answer in answers
    )

    assert info["question_set"] == "V0"
    assert info["question_data"]["count"] == 5
    assert info["vectorstore"]["collection_name"] == spec.name

    assert (run_dir / "experiment.toml").is_file()
    assert (run_dir / "prompt.txt").is_file()

    create_llm_mock.assert_called_once()
    assert retriever.retrieve.await_count == 5
    assert llm.invoke.call_count == 5

# 6. 검색 근거 출처 정보 및 프롬프트 일치 검증

def test_context_metadata_matches_prompt():
    retriever = Mock()
    retriever.retrieve = AsyncMock(
        return_value=[
            RetrievedChunk(
                chunk_id="CHUNK-01",
                doc_id="R001",
                text="사업 예산은 5억 원이다.",
                page_start=7,
                page_end=7,
                score=0.9,
            ),
            RetrievedChunk(
                chunk_id="CHUNK-02",
                doc_id="R002",
                text="사업 예산은 12억 원이다.",
                page_start=12,
                page_end=13,
                score=0.8,
            ),
        ]
    )

    documents = {
        "R001": {
            "agency": "평택시",
            "title": "버스정보시스템 구축",
        },
        "R002": {
            "agency": "울산시",
            "title": "교통정보시스템 구축",
        },
    }

    llm = Mock()
    llm.invoke.return_value.text = "5억 원입니다."
    llm.invoke.return_value.usage_metadata = {}

    question = "평택시 사업 예산은 얼마인가요?"

    result = evaluate_question(
        llm,
        retriever,
        {"qid": "TEST-01", "question": question},
        "test-model",
        top_k=4,
        documents=documents,
    )

    expected_texts = [
        "[R001 | 평택시 | 버스정보시스템 구축 | p.7]\n"
        "사업 예산은 5억 원이다.",
        "[R002 | 울산시 | 교통정보시스템 구축 | p.12-13]\n"
        "사업 예산은 12억 원이다.",
    ]

    assert result["error"] is None

    assert [
        context["text"] for context in result["contexts"]
    ] == expected_texts

    messages = llm.invoke.call_args.args[0]

    expected_context = "\n\n".join(expected_texts)

    assert messages[1] == (
        "human",
        f"참고 문서:\n{expected_context}\n\n질문:\n{question}",
    )

# 7. 외부 추적 방지 검증

@pytest.mark.parametrize(
    "variable",
    [
        "LANGSMITH_TRACING",
        "LANGSMITH_TRACING_V2",
        "LANGCHAIN_TRACING",
        "LANGCHAIN_TRACING_V2",
    ],
)
@pytest.mark.parametrize("source", ["environment", "env_file"])
def test_main_rejects_tracing(tmp_path, monkeypatch, variable, source):
    monkeypatch.setattr(baseline, "PROJECT_ROOT", tmp_path)

    for name in (
        "LANGSMITH_TRACING",
        "LANGSMITH_TRACING_V2",
        "LANGCHAIN_TRACING",
        "LANGCHAIN_TRACING_V2",
    ):
        monkeypatch.delenv(name, raising=False)

    if source == "environment":
        monkeypatch.setenv(variable, "true")
    else:
        (tmp_path / ".env").write_text(
            f"{variable}=true\n",
            encoding="utf-8",
        )

    load_settings_mock = Mock()
    create_llm_mock = Mock()

    monkeypatch.setattr(
        baseline, "load_settings", load_settings_mock
    )
    monkeypatch.setattr(
        baseline, "create_llm", create_llm_mock
    )

    with pytest.raises(JudgeSetupError, match=variable):
        baseline.main([
            "--run", "test-tracing",
            "--changed", "외부 추적 방지 검증",
            "--questions", "questions.json",
        ])

    load_settings_mock.assert_not_called()
    create_llm_mock.assert_not_called()