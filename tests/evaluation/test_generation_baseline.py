import hashlib
import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, create_autospec

import httpx
import openai
import pytest

from evaluation.generation import baseline
from evaluation.generation.judge import JudgeSetupError
from evaluation.generation.baseline import (
    create_run_dir,
    plan_run_dir,
    select_questions,
    get_question_set_version,
    evaluate_question,
    save_run_info,
)
from src.config import GenerationConfig, LLMConfig, RetrievalConfig
from src.retrieval.contract import RetrievedChunk
from src.vectorstore.chroma import IndexSpec


# 1. 실험 경로 검증 (실험 이름 = 실험설정 파일 이름)

def experiment_settings(tmp_path, file_name="01-baseline.toml"):
    config_path = tmp_path / "configs" / file_name
    config_path.parent.mkdir(exist_ok=True)
    config_path.write_text('[llm]\nmodel = "test-model"\n', encoding="utf-8")
    return SimpleNamespace(data_dir=tmp_path / "data", config_file=config_path)


@pytest.mark.parametrize("file_name", ["Baseline.toml", "01_baseline.toml", "-01.toml"])
def test_invalid_experiment_name(tmp_path, file_name):
    with pytest.raises(ValueError):
        plan_run_dir(experiment_settings(tmp_path, file_name), limit=None)


def test_full_run_uses_experiment_folder(tmp_path):
    settings = experiment_settings(tmp_path)
    run_id, run_dir = plan_run_dir(settings, limit=None)

    assert run_id == "01-baseline"
    assert run_dir == tmp_path / "data" / "runs" / "01-baseline" / "generation"
    assert not run_dir.exists()

    create_run_dir(settings, run_dir)
    assert (run_dir.parent / "setting.toml").read_bytes() == settings.config_file.read_bytes()


def test_existing_result_is_refused(tmp_path):
    settings = experiment_settings(tmp_path)
    _, run_dir = plan_run_dir(settings, limit=None)
    create_run_dir(settings, run_dir)

    with pytest.raises(FileExistsError):
        plan_run_dir(settings, limit=None)


def test_changed_setting_is_refused(tmp_path):
    settings = experiment_settings(tmp_path)
    folder = tmp_path / "data" / "runs" / "01-baseline"
    folder.mkdir(parents=True)
    (folder / "setting.toml").write_text("[retrieval]\ntop_k = 9\n", encoding="utf-8")
    _, run_dir = plan_run_dir(settings, limit=None)

    with pytest.raises(ValueError):
        create_run_dir(settings, run_dir)


def test_limited_run_stays_out_of_experiment_folder(tmp_path):
    settings = experiment_settings(tmp_path)
    run_id, run_dir = plan_run_dir(settings, limit=5)

    assert run_dir.parent == tmp_path / "data" / "runs" / "_demo"
    assert run_id == run_dir.name and run_id.startswith("01-baseline-")

    create_run_dir(settings, run_dir)
    assert (run_dir / "setting.toml").is_file()
    assert not (tmp_path / "data" / "runs" / "01-baseline").exists()


def test_demo_run_stays_out_of_experiment_folder(tmp_path):
    # --limit이 없어도 가짜 답변이 실험 결과 자리에 들어가면 안 된다
    _, run_dir = plan_run_dir(experiment_settings(tmp_path), limit=None, demo=True)
    assert run_dir.parent == tmp_path / "data" / "runs" / "_demo"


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

@pytest.mark.parametrize("generation", [GenerationConfig(), GenerationConfig(history=True)])
def test_save_run_info(tmp_path, monkeypatch, generation):
    question_path = tmp_path / "questions.json"
    question_path.write_text("[]", encoding="utf-8")

    chunk_path = tmp_path / "structure_chunks.jsonl"
    chunk_path.write_text("{}", encoding="utf-8")

    config_path = tmp_path / "01-baseline.toml"
    config_path.write_text(
        '[llm]\nmodel = "test-model"\n',
        encoding="utf-8",
    )

    settings = SimpleNamespace(
        data_dir=tmp_path / "data",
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
        generation=generation,
        parent_child=None,
        reranking=None,
        hybrid=None,
    )

    spec = IndexSpec(
        prefix="rfp-test",
        model="test-embedding",
        source_sha256=hashlib.sha256(
            chunk_path.read_bytes()
        ).hexdigest(),
        chunk_count=1,
        provider="openai",
        chunk_method="structure_v2",
    )

    monkeypatch.setattr(
        "evaluation.generation.baseline.get_code_version",
        lambda: {"commit_sha": "test-commit", "dirty": False},
    )

    run_id, run_dir = plan_run_dir(settings, limit=None)
    create_run_dir(settings, run_dir)

    save_run_info(
        run_dir=run_dir,
        run_id=run_id,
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

    assert info["run_id"] == "01-baseline"
    assert info["question_set"] == "V0"
    assert info["question_data"]["count"] == 1
    # 데이터 폴더 밖의 파일이므로 절대경로다. 채점기가 이 위치를 읽는다.
    assert info["question_data"]["path"] == str(question_path.resolve())
    assert info["question_data"]["qids"] == ["TEST-01"]
    assert info["chunk_data"]["sha256"] == spec.source_sha256
    assert info["chunk_data"]["count"] == 1
    assert info["retrieval"]["parent_child"] is None
    assert info["embedding"]["model"] == spec.model
    assert info["vectorstore"]["collection_name"] == spec.name
    assert info["code"]["commit_sha"] == "test-commit"

    assert (run_dir.parent / "setting.toml").is_file()

    # 어떤 기법을 켰는지와, 켠 기법까지 넣은 실제 지시문이 남아야 한다
    prompt = baseline.prompt_record(baseline.SYSTEM_PROMPT, generation)
    assert info["techniques"] == generation.model_dump()
    assert (run_dir / "prompt.txt").read_text(encoding="utf-8") == prompt
    assert info["prompt"]["sha256"] == hashlib.sha256(prompt.encode("utf-8")).hexdigest()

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

    chunk_path = tmp_path / "processed/chunks/test-v1/structure_chunks.jsonl"
    chunk_path.parent.mkdir(parents=True)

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

    config_path = tmp_path / "01-baseline.toml"
    config_path.write_text(
        '[llm]\nmodel = "test-model"\n',
        encoding="utf-8",
    )

    settings = SimpleNamespace(
        data_dir=tmp_path,
        config_file=config_path,
        chunking=SimpleNamespace(method="structure_v2"),
        chunk_file=chunk_path,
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
        generation=GenerationConfig(),
        parent_child=None,
        reranking=None,
        hybrid=None,
    )

    spec = IndexSpec(
        prefix="rfp-test",
        model="test-embedding",
        source_sha256=hashlib.sha256(
            chunk_path.read_bytes()
        ).hexdigest(),
        chunk_count=1,
        provider="openai",
        chunk_method="structure_v2",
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
        baseline, "retriever_builder", Mock(return_value=lambda store: retriever)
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
        "--changed", "전체 실행 흐름 검증",
        "--questions", str(question_path),
    ])

    run_dir = tmp_path / "runs" / "01-baseline" / "generation"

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

    assert info["run_id"] == "01-baseline"
    assert info["question_set"] == "V0"
    assert info["question_data"]["count"] == 5
    assert info["vectorstore"]["collection_name"] == spec.name

    assert (run_dir.parent / "setting.toml").is_file()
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
            "--changed", "외부 추적 방지 검증",
            "--questions", "questions.json",
        ])

    load_settings_mock.assert_not_called()
    create_llm_mock.assert_not_called()


# 8. 스모크(--demo) 검증

def test_missing_chunk_file_stops_with_the_path(tmp_path, monkeypatch, capsys):
    question_path = tmp_path / "questions.json"
    question_path.write_text(json.dumps([{"qid": "TEST-01", "version": "V0", "category": "F", "question": "질문"}]),
                             encoding="utf-8")
    monkeypatch.setenv("RFP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RFP_CONFIG_FILE", "configs/01-baseline.toml")

    with pytest.raises(SystemExit) as error:
        baseline.main(["--demo", "--changed", "스모크", "--questions", str(question_path)])

    assert error.value.code == 2
    # 설정 파일의 [chunking] path 위치를 알려 주고, 결과 폴더는 만들지 않는다.
    assert str(tmp_path / "processed/chunks/structure-v2/structure_chunks.jsonl") in capsys.readouterr().err
    assert not (tmp_path / "runs").exists()


def test_demo_does_not_call_models(tmp_path, monkeypatch):
    questions = [{"qid": "TEST-01", "version": "V0", "category": "F", "question": "테스트 질문"}]
    question_path = tmp_path / "questions.json"
    question_path.write_text(json.dumps(questions), encoding="utf-8")
    chunk_path = tmp_path / "processed/chunks/structure-v2/structure_chunks.jsonl"
    chunk_path.parent.mkdir(parents=True)
    row = {"chunk_id": "CHUNK-01", "doc_id": "R001", "method": "structure_v2", "org": "기관", "biz": "사업",
           "page_start": 1, "page_end": 1, "text": "[기관 | 사업]\n근거"}
    chunk_path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    monkeypatch.setenv("RFP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("RFP_CONFIG_FILE", "configs/01-baseline.toml")

    spec = IndexSpec("rfp-test", "DemoEmbeddings", "0" * 64, 1, "demo", "structure_v2")
    prepare_index = create_autospec(baseline.prepare_index, return_value=nullcontext((Mock(), spec, Mock())))
    create_llm = Mock()
    retriever = Mock()
    retriever.retrieve = AsyncMock(return_value=[RetrievedChunk(
        chunk_id="CHUNK-01", doc_id="R001", text="근거", page_start=1, page_end=1, score=0.9)])
    monkeypatch.setattr(baseline, "prepare_index", prepare_index)
    monkeypatch.setattr(baseline, "create_llm", create_llm)
    monkeypatch.setattr(baseline.chroma, "open_store", Mock())
    monkeypatch.setattr(baseline, "retriever_builder", Mock(return_value=lambda store: retriever))

    baseline.main(["--demo", "--changed", "스모크", "--questions", str(question_path)])

    create_llm.assert_not_called()
    assert prepare_index.call_args.kwargs["use_configured"] is False
    assert [p.name for p in (tmp_path / "runs").iterdir()] == ["_demo"]
    run_dir, = (tmp_path / "runs/_demo").iterdir()
    answer = json.loads((run_dir / "answers.jsonl").read_text(encoding="utf-8"))
    info = json.loads((run_dir / "run_info.json").read_text(encoding="utf-8"))
    assert answer["model"] == info["generation"]["model"] == "demo"
    assert answer["error"] is None and answer["answer"]


def run_demo(tmp_path):
    """색인과 검색은 실제 코드로, 답변만 정해진 글로 문항 하나를 실행하고 (답변, run_info)를 돌려준다."""
    question_path = tmp_path / "questions.json"
    question_path.write_text(json.dumps([{"qid": "TEST-01", "version": "V1", "category": "F", "question": "사업 예산 100원"}]),
                             encoding="utf-8")
    baseline.main(["--demo", "--changed", "스모크", "--questions", str(question_path)])
    run_dir, = (tmp_path / "inputs/runs/_demo").iterdir()
    return (json.loads((run_dir / "answers.jsonl").read_text(encoding="utf-8")),
            json.loads((run_dir / "run_info.json").read_text(encoding="utf-8")))


def test_parent_child_gives_the_parent_to_the_model_and_is_recorded(parent_child, indexed, tmp_path):
    answer, info = run_demo(tmp_path)

    assert answer["error"] is None
    contexts = {context["chunk_id"]: context["text"] for context in answer["contexts"]}
    assert set(contexts) == {"A#0000", "B#0000"} and "사업 기간 1년" in contexts["A#0000"]
    assert info["retrieval"]["parent_child"] == {
        "parent_path": "processed/chunks/test-parent-v1/structure_chunks.jsonl",
        "parent_sha256": hashlib.sha256(parent_child.read_bytes()).hexdigest(),
        "candidate_k": 20,
    }
    # chunk_data는 색인한 child 파일이다
    assert info["chunk_data"]["sha256"] == hashlib.sha256(indexed.read_bytes()).hexdigest()


def test_parent_file_that_does_not_match_stops_before_the_result_folder(parent_child, indexed, tmp_path, capsys):
    parent_child.write_text(parent_child.read_text(encoding="utf-8").splitlines()[0], encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        run_demo(tmp_path)

    assert error.value.code == 2
    assert "짝이 맞지 않습니다" in capsys.readouterr().err
    assert not (tmp_path / "inputs/runs").exists()
