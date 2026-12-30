"""구조 청크 변환, K별 집계와 실패 분류를 외부 API 없이 검증한다."""

import csv
import hashlib
import json
import sys

import pytest

from evaluation.retrieval.analysis import classify
from evaluation.retrieval.dataset import CATEGORIES
from evaluation import corpus
from evaluation.retrieval.experiment import digest, load_structure, main


def test_structure_input(tmp_path):
    path = tmp_path / "chunks.jsonl"
    chunk = dict(chunk_id="R006#1", doc_id="R006", duplicate_doc_ids=["R075"],
                 method="structure_v2", pages=[1, 2], page_start=1, page_end=2,
                 text="[사업]\n예산", org="기관", biz="사업", spans=[["", 1, 0, 1], ["", 2, 0, 1]])
    path.write_text(json.dumps(chunk))
    _, chunks, lookup = load_structure(path, digest(path), "structure_v2")
    assert lookup.canonical("R075") == "R006"
    assert chunks[0].page_content == chunk["text"]
    assert chunks[0].id == chunk["chunk_id"]
    assert chunks[0].metadata == {
        "chunk_id": "R006#1", "doc_id": "R006", "page": 1, "page_end": 2,
        "agency": "기관", "title": "사업",
    }
    with pytest.raises(ValueError, match="SHA-256"):
        load_structure(path, "unknown", "structure_v2")
    # 설정의 chunking.method와 다른 청크 파일은 색인·평가 전에 멈춘다
    with pytest.raises(ValueError, match="chunking.method"):
        load_structure(path, digest(path), "structure_v3")


def test_failure_review():
    row = dict(service_error=None, document_error=None, review={}, document_fixed=False,
               evidence_ranks={"a": 1, "b": None}, missing_groups=["b"], filters={},
               relevant_doc_ids=["A"], service_doc_ids=["A"], document_ranks=["A"])
    assert classify(row) == "근거 일부 누락"
    assert classify(dict(row, review={"0": "검토"})) == "채점 검토"
    assert classify(dict(row, service_error="TimeoutError")) == "검색 오류"
    assert classify(dict(row, missing_groups=[])) is None
    # 정답 문서가 서비스 결과에도 없을 때, 문서 순위를 쟀으면 상위 5개 문서에도 없었는지까지 나눈다.
    missed = dict(row, service_doc_ids=["B"], document_ranks=["B"])
    assert classify(missed) == "정답 문서 미검색@5"
    assert classify(dict(missed, document_ranks=None)) == "서비스 K 내 정답 문서 누락"


@pytest.mark.parametrize("override", [[], [5], [1, 5, 1]])
def test_structure_experiment(tmp_path, monkeypatch, override, indexed):
    monkeypatch.chdir(tmp_path)
    output = tmp_path / "results"
    monkeypatch.setattr(sys, "argv", ["experiment", "--question-set", "V1", "--output", str(output)])
    if override:
        sys.argv.extend(["--k", *map(str, override)])
    main()
    service_k = 9
    expected = list(dict.fromkeys(override or [service_k]))
    config = json.loads((output / "config.json").read_text())
    assert config["service_k"] == service_k
    assert config["question_set"] == "V1"
    assert config["evaluation_ks"] == expected
    # 실험 이름은 실험설정 파일 이름, 설정 파일 지문도 함께 남긴다
    assert config["experiment"] == "experiment"
    assert config["setting_sha256"] == digest(tmp_path / "configs/experiment.toml")
    assert config["document_k"] == [1, 5]
    assert config["document_candidates"] == 50
    assert config["indexed_chunks"] == config["chunks"] == 2
    assert config["dimensions"] == 2048 and not config["semantic"]
    assert len((output / "records.jsonl").read_text().splitlines()) == 4 * len(expected)
    with (output / "comparison.csv").open(encoding="utf-8-sig") as stream:
        summary = {int(r["k"]): r for r in csv.DictReader(stream)
                   if r["scenario"] == "full" and r["evidence_groups"] == "all"}
    assert set(summary) == set(expected)
    for k, row in summary.items():
        assert float(row["evidence_recall"]) == (.5 if k == 1 else 1)
        assert float(row["document_hit_at_1"]) == .5
        assert float(row["document_hit_at_5"]) == 1
    assert len((output / "failures.csv").read_text().splitlines()) == (2 if 1 in expected else 1)
    with pytest.raises(SystemExit):
        main()


def test_index_count_mismatch_stops_before_evaluation(tmp_path, monkeypatch, indexed, capsys):
    monkeypatch.chdir(tmp_path)
    import chromadb

    with chromadb.PersistentClient(path=str(tmp_path / "chroma")) as client:
        client.list_collections()[0].delete(ids=["A#0000"])
    output = tmp_path / "incomplete"
    monkeypatch.setattr(sys, "argv", ["experiment", "--question-set", "V1", "--output", str(output)])
    with pytest.raises(SystemExit):
        main()
    assert "Chroma 색인 개수 불일치" in capsys.readouterr().err
    assert not output.exists()


def test_v0_is_the_default_question_set(tmp_path, monkeypatch, indexed):
    """질문셋을 고르지 않으면 V0로, V0 문서만 검색해 평가한다. 어떤 질문셋이었는지 config.json에 남긴다."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(corpus, "V0_DOC_IDS", ("A",))
    questions = [
        dict(qid=f"V0-{key}-{i:02}", category=category, question="사업 예산",
             expected_behavior="no_answer" if key == "N" else "answer",
             history=[{"role": "user", "content": "앞 질문"}] if key == "C" else [],
             evidence=[] if key == "N" else [dict(doc_id="A", page=1, quote="사업 예산 100원")])
        for key, category in CATEGORIES.items() for i in range(1, 11)
    ]
    folder = tmp_path / "inputs/evaluation/v0"
    folder.mkdir(parents=True)
    modes = {"M": "multi_document", "N": "no_answer", "C": "conversational"}
    labels = [
        dict(qid=q["qid"], retrieval=dict(
            evaluation_mode=modes.get(q["qid"][3], "standard"),
            relevant_doc_ids=["A"] if q["evidence"] else [],
            evidence_groups=[dict(group_id="G1", description="예산", evidence_indices=[0], match_type="all")]
            if q["evidence"] else [],
            filters={}, filter_source=None, standalone_question=None, retrieval_tags=[]))
        for q in questions
    ]
    raw = json.dumps(questions).encode()
    (folder / "v0_questions_50.json").write_bytes(raw)
    (folder / "v0_questions_50.sha256").write_text(hashlib.sha256(raw).hexdigest())
    (folder / "v0_retrieval_labels.json").write_text(json.dumps(labels), encoding="utf-8")
    output = tmp_path / "v0"
    monkeypatch.setattr(sys, "argv", ["experiment", "--output", str(output)])
    main()
    config = json.loads((output / "config.json").read_text())
    assert config["question_set"] == "V0" and config["questions"] == 30
    assert set(config["inputs_sha256"]) == {
        "structure_chunks.jsonl", "v0_questions_50.json", "v0_retrieval_labels.json", "v0_questions_50.sha256"}
    assert config["documents"] == 1 and config["search_doc_ids"] == ["A"] and config["indexed_chunks"] == 2
    records = [json.loads(line) for line in (output / "records.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {doc_id for r in records for doc_id in r["service_doc_ids"]} == {"A"}


@pytest.mark.parametrize("invalid", ["0", "21"])
def test_invalid_k_before_indexing(monkeypatch, invalid):
    monkeypatch.setattr(sys, "argv", ["experiment", "--k", invalid])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2


def test_search_reads_the_configured_chunk_file(indexed, monkeypatch, capsys):
    from src.pipelines.rag.search import main as search

    monkeypatch.setattr(sys, "argv", ["search", "사업 예산", "--agency", "나시청"])
    search()
    result = capsys.readouterr().out
    assert "200원" in result and "100원" not in result


@pytest.mark.parametrize(("options", "expected_k"), [([], 1), (["--k", "2"], 2)])
def test_search_config_and_override(indexed, monkeypatch, capsys, options, expected_k):
    structure_path = indexed
    from src.pipelines.rag.search import main as search

    config_path = structure_path.parents[4] / "search.toml"
    config_path.write_text(
        '[retrieval]\ntop_k = 1\nmetadata_similarity_threshold = 0.8\n'
        '[embedding]\nprovider = "openai"\nmodel = "test-model"\n'
        '[chunking]\nmethod = "structure_v2"\npath = "processed/chunks/test-v1/structure_chunks.jsonl"\n'
        '[vectorstore]\ncollection_name = "rfp-test"\n'
        '[llm]\nprovider = "openai"\nmodel = "test-model"\ntimeout_seconds = 1\nmax_retries = 0\n'
        '[document_search]\nmin_name_similarity = 0.6\n'
    )
    monkeypatch.setenv("RFP_CONFIG_FILE", str(config_path))
    monkeypatch.setattr(sys, "argv", ["search", "사업 예산", *options])
    search()
    assert capsys.readouterr().out.count(" | p.1]") == expected_k


def test_configured_model_in_search_and_evaluation(indexed, tmp_path, monkeypatch):
    from src.embeddings import openai_embeddings
    from src.embeddings.demo_embeddings import DemoEmbeddings
    from src.pipelines.rag.search import main as search

    models = []

    def fake_openai(*, model, api_key):
        assert api_key == "test-only-key"
        models.append(model)
        return DemoEmbeddings()

    monkeypatch.setenv("OPENAI_API_KEY", "test-only-key")
    monkeypatch.setattr(openai_embeddings, "OpenAIEmbeddings", fake_openai)
    from src.pipelines.rag import build_index
    monkeypatch.setattr(sys, "argv", ["build_index", "--openai"])
    build_index.main()
    monkeypatch.setattr(sys, "argv", ["search", "사업 예산", "--openai"])
    search()
    output = tmp_path / "results"
    monkeypatch.setattr(sys, "argv", ["experiment", "--question-set", "V1", "--openai", "--output", str(output)])
    main()
    config = json.loads((output / "config.json").read_text())
    assert models == ["test-model"] * 3
    assert config["model"] == "test-model"
    assert config["metadata_similarity_threshold"] == 0.8


@pytest.mark.parametrize("command", ["build_index", "search", "experiment"])
def test_chunk_file_cannot_be_chosen_on_the_command_line(command, structure_path, monkeypatch, capsys):
    # 청크 파일은 설정 파일의 [chunking] path만 정한다. 실험 폴더의 setting.toml과 실제로 쓴 파일이 달라지지 않는다.
    from src.pipelines.rag import build_index
    from src.pipelines.rag.search import main as search

    monkeypatch.setattr(sys, "argv", [command, "--structure", str(structure_path)])
    with pytest.raises(SystemExit) as error:
        {"build_index": build_index.main, "search": search, "experiment": main}[command]()
    assert error.value.code == 2
    assert "--structure" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["build_index", "search", "experiment"])
def test_missing_chunk_file_shows_the_path(command, structure_path, monkeypatch, capsys):
    from src.pipelines.rag import build_index
    from src.pipelines.rag.search import main as search

    structure_path.unlink()
    options = ["--question-set", "V1"] if command == "experiment" else ["사업 예산"] if command == "search" else []
    monkeypatch.setattr(sys, "argv", [command, *options])
    with pytest.raises(SystemExit) as error:
        {"build_index": build_index.main, "search": search, "experiment": main}[command]()
    assert error.value.code == 2
    # 문자열로 적지 않고 Path로 비교한다. Windows에서는 경로의 구분자가 \로 출력된다.
    assert str(structure_path) in capsys.readouterr().err


@pytest.mark.parametrize("command", ["search", "experiment"])
def test_openai_requires_key_before_indexing(command, structure_path, monkeypatch, capsys):
    from src.pipelines.rag.search import main as search

    monkeypatch.setenv("OPENAI_API_KEY", "")
    options = ["--question-set", "V1"] if command == "experiment" else []
    monkeypatch.setattr(sys, "argv", [command, "--openai", *options])
    with pytest.raises(SystemExit) as error:
        (search if command == "search" else main)()
    assert error.value.code == 2
    assert "OPENAI_API_KEY" in capsys.readouterr().err


@pytest.fixture
def local_provider(structure_path):
    """설정 파일의 [embedding] provider를 local로 바꾼다. [llm]의 provider는 그대로 둔다."""
    config_path = structure_path.parents[4] / "configs/experiment.toml"
    text = config_path.read_text(encoding="utf-8")
    config_path.write_text(text.replace('[embedding]\nprovider = "openai"', '[embedding]\nprovider = "local"'),
                           encoding="utf-8")
    return structure_path


@pytest.mark.parametrize("command", ["build_index", "search", "experiment"])
def test_openai_option_is_refused_when_provider_is_local(command, local_provider, monkeypatch, capsys):
    from src.pipelines.rag import build_index
    from src.pipelines.rag.search import main as search

    monkeypatch.setattr(sys, "argv", [command, "--openai"])
    with pytest.raises(SystemExit) as error:
        {"build_index": build_index.main, "search": search, "experiment": main}[command]()
    assert error.value.code == 2
    assert "--configs-provider" in capsys.readouterr().err


def test_configs_provider_indexes_and_evaluates_with_the_local_server(local_provider, tmp_path, monkeypatch):
    import chromadb
    from src.embeddings import openai_embeddings
    from src.embeddings.demo_embeddings import DemoEmbeddings
    from src.pipelines.rag import build_index

    calls = []

    def fake_embeddings(**kwargs):
        calls.append(kwargs)
        return DemoEmbeddings()

    monkeypatch.setenv("RFP_LOCAL_EMBEDDING_BASE_URL", "http://localhost:8001/v1")
    monkeypatch.setattr(openai_embeddings, "OpenAIEmbeddings", fake_embeddings)
    monkeypatch.setattr(build_index.chroma, "create_client",
                        lambda *_: chromadb.PersistentClient(path=str(tmp_path / "chroma")))
    monkeypatch.setattr(sys, "argv", ["build_index", "--configs-provider"])
    build_index.main()
    output = tmp_path / "results"
    monkeypatch.setattr(sys, "argv", ["experiment", "--question-set", "V1", "--configs-provider", "--output", str(output)])
    main()

    config = json.loads((output / "config.json").read_text())
    assert config["embedding_provider"] == "local"
    assert "-local-" in config["collection"]
    assert {call["base_url"] for call in calls} == {"http://localhost:8001/v1"}
    assert all(call["api_key"] == "EMPTY" for call in calls)


def test_openai_and_configs_provider_cannot_be_used_together(structure_path, monkeypatch, capsys):
    from src.pipelines.rag import build_index

    monkeypatch.setattr(sys, "argv", ["build_index", "--openai", "--configs-provider"])
    with pytest.raises(SystemExit) as error:
        build_index.main()
    assert error.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


def test_search_shows_the_parent_when_the_setting_has_parent_child(parent_child, indexed, monkeypatch, capsys):
    from src.pipelines.rag.search import main as search

    monkeypatch.setattr(sys, "argv", ["search", "사업 예산", "--agency", "나시청"])
    search()
    # child에는 예산만 있고, 기간은 parent에만 있다.
    result = capsys.readouterr().out
    assert "사업 예산 200원\n\n사업 기간 2년" in result and "100원" not in result


@pytest.mark.parametrize("command", ["search", "experiment"])
def test_parent_child_problem_is_shown_without_a_traceback(command, parent_child, indexed, monkeypatch, capsys):
    from src.pipelines.rag.search import main as search

    parent_child.unlink()
    monkeypatch.setattr(sys, "argv", [command, *(["사업 예산"] if command == "search" else ["--question-set", "V1"])])
    with pytest.raises(SystemExit) as error:
        {"search": search, "experiment": main}[command]()
    assert error.value.code == 2
    assert "[parent_child]" in capsys.readouterr().err


def test_retrieval_evaluation_scores_the_parent(parent_child, indexed, tmp_path, monkeypatch):
    """parent-child 검색은 돌려준 parent로 근거 지표만 잰다. 문서 순위는 child candidate_k개로 잴 수 없어 비워 둔다."""
    import tiktoken

    # 근거를 parent에만 있는 사업 기간으로 바꾼다. child로 채점하면 근거를 찾지 못한다.
    questions_path = tmp_path / "inputs/evaluation/v1/v1_questions_50.json"
    questions = json.loads(questions_path.read_bytes())
    for question in questions:
        if question["qid"] in ("V1-F-01", "V1-F-02"):
            question["evidence"][0]["quote"] = f"사업 기간 {question['qid'][-1]}년"
    raw = json.dumps(questions).encode()
    questions_path.write_bytes(raw)
    questions_path.with_suffix(".sha256").write_text(hashlib.sha256(raw).hexdigest())

    contexts = []

    class FakeEncoding:
        name = "fake"

        def encode_ordinary(self, text):
            contexts.append(text)
            return [0] * len(text)

    monkeypatch.setattr(tiktoken, "get_encoding", lambda _: FakeEncoding())
    output = tmp_path / "results"
    monkeypatch.setattr(sys, "argv", ["experiment", "--question-set", "V1", "--tokens", "--output", str(output)])
    main()

    config = json.loads((output / "config.json").read_text(encoding="utf-8"))
    assert config["parent_child"] == {
        "parent_path": "processed/chunks/test-parent-v1/structure_chunks.jsonl",
        "parent_sha256": digest(parent_child), "candidate_k": 20}
    assert config["inputs_sha256"]["structure_chunks.jsonl"] == digest(indexed)
    assert config["document_candidates"] is None
    records = [json.loads(line) for line in (output / "records.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {hit["chunk_id"] for r in records for hit in r["service_hits"]} == {"A#0000", "B#0000"}
    assert all(r["document_ranks"] is None and r["document_candidates"] is None for r in records)
    assert contexts and all("사업 기간" in text for text in contexts)
    with (output / "comparison.csv").open(encoding="utf-8-sig") as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        assert float(row["evidence_recall"]) == 1
        assert row["document_hit_at_1"] == row["document_hit_at_5"] == ""
        assert row["document_count"] == "0"


def test_k_over_the_child_candidates_is_refused(parent_child, indexed, tmp_path, monkeypatch, capsys):
    # child를 candidate_k개만 찾으므로 그보다 많은 parent는 나올 수 없다. 적게 찾은 점수가 K의 점수로 남지 않게 한다.
    path = tmp_path / "configs/experiment.toml"
    path.write_text(path.read_text(encoding="utf-8").replace("candidate_k = 20", "candidate_k = 9"), encoding="utf-8")
    output = tmp_path / "results"
    monkeypatch.setattr(sys, "argv", ["experiment", "--question-set", "V1", "--k", "10", "--output", str(output)])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert "candidate_k(9)" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize("enabled", [False, True])
def test_child_mmr_experiment_uses_toml(parent_child, indexed, tmp_path, monkeypatch, enabled):
    from unittest.mock import Mock
    from src.retrieval import mmr_retriever

    path = tmp_path / "configs/experiment.toml"
    settings = path.read_text().replace("top_k = 9", "top_k = 1").replace("candidate_k = 20", "candidate_k = 1")
    path.write_text(settings + f'[mmr]\nenabled = {str(enabled).lower()}\nstage = "child"\n'
                    'fetch_k = 2\nlambda_mult = 0.35\n')
    select = Mock(wraps=mmr_retriever.mmr_select)
    monkeypatch.setattr(mmr_retriever, "mmr_select", select)
    output = tmp_path / "results"
    monkeypatch.setattr(sys, "argv", ["experiment", "--question-set", "V1", "--output", str(output)])
    main()

    config = json.loads((output / "config.json").read_text())
    assert config["mmr"] == dict(enabled=enabled, stage="child", fetch_k=2, lambda_mult=0.35)
    assert config["evaluation_ks"] == [1]
    assert "src/retrieval/mmr.py" in config["source_sha256"]
    records = [json.loads(line) for line in (output / "records.jsonl").read_text().splitlines()]
    assert records and all(not r["service_error"] and len(r["service_hits"]) == 1 for r in records)
    assert select.called == enabled
    for call in select.call_args_list:
        assert call.args[2:] == (1, 0.35)
